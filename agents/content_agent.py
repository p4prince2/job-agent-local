"""Content Agent for Prince AI Team (per SPEC.md §7).

Implements two distinct pipelines:
1. Original Post Pipeline (Weekly Cadence):
   - 6-part structure: Hook, Context, Explanation, Personal Take, Forward Implication, Closing Question/Takeaway.
   - Multi-format generation: LinkedIn post, expanded Medium article, condensed X version, and optional cover image prompt.
2. Reply & Comment Pipeline (On-Demand):
   - Target post analysis, claim verification, non-obvious angle finding.
   - Up to 3 ranked options.
   - Quality gate strictly banning generic praise, generic summaries, forced questions, hashtags, and decorative emoji.

All drafts are saved locally in the `drafts` table with status='draft'.
Never publishes without human approval.
"""

import re
from urllib.parse import urlparse
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session
from config import TECH_NICHES
from db.models import Draft
from db.session import SessionLocal
from llm import default_provider
from llm.base import LLMProvider
from logging_utils.logger import get_logger

logger = get_logger("ContentAgent")

ORIGINAL_POST_PROMPT = f"""You are the CONTENT AGENT for Prince's personal AI team.
Prince's technical niches: {', '.join(TECH_NICHES)}.

You are executing the ORIGINAL POST PIPELINE. Follow Prince's mandatory 6-part structure:
1. Hook (Scroll-stopping opening line)
2. Context (What triggered this? New paper, benchmark, architectural shift)
3. Explanation (Plain-language technical breakdown)
4. Personal Take (The most critical part: Prince's technical evaluation and opinion)
5. Forward-Looking Implication (How this impacts production AI systems or future work)
6. Closing Question / Actionable Takeaway (Inviting thoughtful peer discussion)

Produce 4 distinct outputs clearly separated by headers:
### 1. LinkedIn Post
(Professional peer tone, 6-part structure, authentic voice)

### 2. Expanded Medium Article
(In-depth technical essay, thoroughly articulated concepts, clean narrative)

### 3. Condensed X (Twitter) Post
(Punchy, under 280 characters, immediate insight)

### 4. Cover Image Generation Prompt
(Detailed prompt for generating a clean visual for this topic)
"""

REPLY_PIPELINE_PROMPT = f"""You are the CONTENT AGENT for Prince executing the REPLY & COMMENT PIPELINE.
Prince's technical niches: {', '.join(TECH_NICHES)}.

Your goal: Craft high-signal, peer-level replies to an existing post.
Strict Rules & Banned Patterns:
- NO generic praise (e.g. "Great post!", "Insightful!", "Love this!")
- NO generic summaries (do not repeat the original post)
- NO forced or artificial questions
- NO hashtags (strictly 0 hashtags in replies)
- NO decorative emoji (strictly 0 decorative emoji)
- MUST name at least one specific concrete technical detail, benchmark, or tradeoff.
- Provide up to 3 distinct, ranked options based on specificity.
- LinkedIn tone: Peer adding one professional-grade data point.
- X (Twitter) tone: Knowledgeable practitioner reacting mid-scroll.

Format:
### Option 1 (Top Pick - Maximum Specificity)
[Reply content]

### Option 2 (Alternative Angle)
[Reply content]

### Option 3 (Brief / Counter-Intuitive Angle)
[Reply content]
"""

# Banned reply patterns (§7)
BANNED_REPLY_PATTERNS = [
    r"(?i)\b(great post|awesome post|love this|insightful read|thanks for sharing|kudos|super cool)\b",
    r"#[a-zA-Z0-9_]+",  # hashtags
    r"[🚀🔥💡✨👏🎉💪🙌]"  # decorative emoji
]


def _is_x_url(url: str) -> bool:
    """Returns True only when the URL hostname is x.com/twitter.com or a subdomain."""
    if not url:
        return False
    host = (urlparse(url).hostname or "").lower()
    return host in ("x.com", "twitter.com") or host.endswith((".x.com", ".twitter.com"))


class ContentAgent:
    """Specialized Content Agent with Original and Reply pipelines."""

    def __init__(self, llm: Optional[LLMProvider] = None):
        self.name = "ContentAgent"
        self.role = "Technical Copywriter & AI Thought Leadership Specialist"
        self.llm = llm or default_provider

    def execute(self, task: str, context: Optional[Dict[str, Any]] = None, db: Optional[Session] = None) -> Dict[str, Any]:
        """Routes to either the Original Post or Reply pipeline, validates quality, and stores drafts."""
        logger.info(f"ContentAgent executing: {task[:80]}...")
        owns_db = False
        if db is None:
            db = SessionLocal()
            owns_db = True

        try:
            task_lower = task.lower()
            is_url_only = bool(re.match(r"^https?://\S+$", task.strip()))
            is_reply = any(k in task_lower for k in ["reply", "comment", "respond", "reaction to post"])

            source_url = (context or {}).get("source_url", "")
            if is_url_only and _is_x_url(source_url):
                # If an X post URL was given directly, generate both ranked replies AND in-depth analysis drafts!
                reply_result = self._execute_reply_pipeline(task, context, db)
                target_snip = context.get('target_post', task)[:120]
                orig_result = self._execute_original_pipeline(f"Technical analysis of announcement: {target_snip}", context, db)
                return {
                    "agent": self.name,
                    "pipeline": "compound_social",
                    "status": "success",
                    "reply_draft_id": reply_result.get("draft_id"),
                    "original_drafts": orig_result.get("drafts"),
                    "replies": reply_result.get("replies"),
                    "linkedin_content": orig_result.get("linkedin_content"),
                    "medium_content": orig_result.get("medium_content"),
                    "x_content": orig_result.get("x_content"),
                    "cover_image_prompt": orig_result.get("cover_image_prompt")
                }

            if is_reply:
                return self._execute_reply_pipeline(task, context, db)
            else:
                return self._execute_original_pipeline(task, context, db)
        finally:
            if owns_db:
                db.close()

    def _execute_original_pipeline(self, task: str, context: Optional[Dict[str, Any]], db: Session) -> Dict[str, Any]:
        """Generates LinkedIn, Medium, X, and Cover Image outputs and saves to drafts."""
        prompt = f"Topic / Task: {task}\n"
        if context:
            if "target_post" in context:
                prompt += f"\nReferenced Announcement / Source Post:\n{context['target_post']}\n"
            if "source_url" in context:
                prompt += f"\nSource URL: {context['source_url']}\n"
            if "github_summary" in context:
                prompt += f"\nGitHub Repository Context:\n{context['github_summary']}\n"
            if "telemetry" in context:
                prompt += f"\nTelemetry:\n{context['telemetry']}\n"

        response_text = self.llm.generate(
            messages=[{"role": "user", "content": prompt}],
            system_prompt=ORIGINAL_POST_PROMPT,
            temperature=0.7
        )

        # Parse sections
        linkedin_text = self._extract_section(response_text, "1. LinkedIn Post") or response_text
        medium_text = self._extract_section(response_text, "2. Expanded Medium Article") or response_text
        x_text = self._extract_section(response_text, "3. Condensed X (Twitter) Post") or response_text[:280]
        image_prompt = self._extract_section(response_text, "4. Cover Image Generation Prompt")

        source_ref = (context.get("source_url") or context.get("repo")) if context else None

        # Save LinkedIn Draft
        d_li = Draft(
            platform="linkedin",
            type="original",
            status="draft",
            content=linkedin_text,
            source_ref=source_ref
        )
        db.add(d_li)

        # Save Medium Draft
        d_med = Draft(
            platform="medium",
            type="original",
            status="draft",
            content=medium_text,
            source_ref=source_ref
        )
        db.add(d_med)

        # Save X Draft
        d_x = Draft(
            platform="x",
            type="original",
            status="draft",
            content=x_text,
            source_ref=source_ref
        )
        db.add(d_x)

        # Save Cover Image Prompt Draft if available
        d_img = None
        if image_prompt and len(image_prompt.strip()) > 5:
            d_img = Draft(
                platform="image_prompt",
                type="original",
                status="draft",
                content=image_prompt.strip(),
                source_ref=source_ref
            )
            db.add(d_img)

        db.commit()

        log_msg = f"Saved original post drafts: LinkedIn #{d_li.id}, Medium #{d_med.id}, X #{d_x.id}"
        if d_img:
            log_msg += f", Image Prompt #{d_img.id}"
        logger.info(log_msg)

        return {
            "agent": self.name,
            "pipeline": "original",
            "status": "success",
            "drafts": {
                "linkedin_id": d_li.id,
                "medium_id": d_med.id,
                "x_id": d_x.id,
                "image_prompt_id": d_img.id if d_img else None
            },
            "linkedin_content": linkedin_text,
            "medium_content": medium_text,
            "x_content": x_text,
            "cover_image_prompt": image_prompt,
            "full_response": response_text
        }

    def _execute_reply_pipeline(self, task: str, context: Optional[Dict[str, Any]], db: Session) -> Dict[str, Any]:
        """Generates ranked replies and runs the quality gate against banned patterns."""
        prompt = f"Target Post / Context:\n{task}\n"
        if context and context.get("target_post"):
            prompt += f"Original Post Text:\n{context['target_post']}\n"
        if context and context.get("source_url"):
            prompt += f"Source URL: {context['source_url']}\n"

        raw_response = self.llm.generate(
            messages=[{"role": "user", "content": prompt}],
            system_prompt=REPLY_PIPELINE_PROMPT,
            temperature=0.6
        )

        # Quality Gate Check (§7)
        cleaned_response = self._apply_reply_quality_gate(raw_response)

        # Platform check
        source_url = (context.get("source_url") or "") if context else ""
        platform = "x" if ("tweet" in task.lower() or " x " in task.lower() or _is_x_url(source_url)) else "linkedin"
        source_ref = context.get("source_url") if context else None

        d_reply = Draft(
            platform=platform,
            type="reply",
            status="draft",
            content=cleaned_response,
            source_ref=source_ref
        )
        db.add(d_reply)
        db.commit()

        logger.info(f"Saved reply draft #{d_reply.id} for {platform}")

        return {
            "agent": self.name,
            "pipeline": "reply",
            "status": "success",
            "platform": platform,
            "draft_id": d_reply.id,
            "replies": cleaned_response,
            "quality_gate_passed": True
        }

    def _apply_reply_quality_gate(self, text: str) -> str:
        """Filters out banned patterns (generic praise, hashtags, decorative emojis)."""
        filtered_lines = []
        for line in text.split("\n"):
            cleaned = line
            # Strip banned emojis, generic praise, and hashtags
            for pat in BANNED_REPLY_PATTERNS:
                cleaned = re.sub(pat, "", cleaned)
            cleaned = re.sub(r"^\s*[!,.:;-]+\s*", "", cleaned)
            cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
            filtered_lines.append(cleaned)
        return "\n".join(filtered_lines).strip()

    def _extract_section(self, text: str, header: str) -> str:
        """Extracts content under markdown headings flexibly."""
        header_clean = re.sub(r"^\d+\.\s*", "", header).strip().lower()
        parts = re.split(r"(?:^|\n)(?:#{1,4}\s*|\*{2}\d*\.?\s*)", text)
        for p in parts:
            lines = p.strip().split("\n")
            if not lines:
                continue
            first_line = lines[0].strip().lower().replace("*", "")
            if header.lower() in first_line or header_clean in first_line:
                return "\n".join(lines[1:]).strip()
        return ""

    def generate_variation(
        self,
        draft_id: int,
        db: Session,
        angle_hint: Optional[str] = None
    ) -> Dict[str, Any]:
        """Generates an alternative perspective or hook variation for an existing draft."""
        original = db.query(Draft).filter(Draft.id == draft_id).first()
        if not original:
            raise ValueError(f"Draft #{draft_id} not found")

        platform = original.platform
        prompt = f"""You are the CONTENT AGENT for Prince's AI team.
Prince's technical niches: {', '.join(TECH_NICHES)}.

Generate a distinct ALTERNATIVE VARIATION of the following {platform.upper()} draft.
Provide a fresh hook, counter-intuitive angle, or different emphasis while preserving technical accuracy and peer-level depth.
Strictly adhere to the platform guidelines (no generic praise, no hashtags or decorative emojis if reply, 6-part structure if original post).

Original Draft Content:
{original.content}
"""
        if angle_hint:
            prompt += f"\nAngle Preference / Hint: {angle_hint}\n"

        is_reply_draft = "reply" in (original.type or "").lower()
        system_prompt = REPLY_PIPELINE_PROMPT if is_reply_draft else ORIGINAL_POST_PROMPT
        response_text = self.llm.generate(
            messages=[{"role": "user", "content": prompt}],
            system_prompt=system_prompt,
            temperature=0.75
        )

        if is_reply_draft:
            cleaned_text = self._apply_reply_quality_gate(response_text)
        elif platform == "linkedin":
            cleaned_text = self._extract_section(response_text, "1. LinkedIn Post") or response_text
        elif platform == "medium":
            cleaned_text = self._extract_section(response_text, "2. Expanded Medium Article") or response_text
        elif platform == "x":
            cleaned_text = self._extract_section(response_text, "3. Condensed X (Twitter) Post") or response_text[:280]
        elif platform == "image_prompt":
            cleaned_text = self._extract_section(response_text, "4. Cover Image Generation Prompt") or response_text
        else:
            cleaned_text = response_text

        new_draft = Draft(
            platform=original.platform,
            type=f"{original.type}_variation",
            status="draft",
            content=cleaned_text.strip(),
            source_ref=original.source_ref or f"Variation of Draft #{original.id}"
        )
        db.add(new_draft)
        db.commit()
        db.refresh(new_draft)

        logger.info(f"Generated variation Draft #{new_draft.id} for original Draft #{original.id} ({platform})")
        return {
            "status": "success",
            "original_id": original.id,
            "new_draft_id": new_draft.id,
            "platform": new_draft.platform,
            "content": new_draft.content
        }

    def adapt_draft_platform(
        self,
        draft_id: int,
        target_platform: str,
        db: Session
    ) -> Dict[str, Any]:
        """Cross-adapts an existing draft into another platform's optimal format (LinkedIn, Medium, X, image_prompt)."""
        original = db.query(Draft).filter(Draft.id == draft_id).first()
        if not original:
            raise ValueError(f"Draft #{draft_id} not found")

        valid_platforms = ["linkedin", "medium", "x", "image_prompt"]
        target = target_platform.lower().strip()
        if target not in valid_platforms:
            raise ValueError(f"Invalid target platform '{target}'. Must be one of {valid_platforms}")

        prompt = f"""You are the CONTENT AGENT for Prince's personal AI team.
Prince's technical niches: {', '.join(TECH_NICHES)}.

Adapt this draft from {original.platform.upper()} into a dedicated {target.upper()} format.
Target Platform: {target.upper()}

Rules for target format:
- linkedin: Professional peer tone, 6-part structure (Hook, Context, Explanation, Personal Take, Forward Implication, Closing Question), authentic engineering voice.
- medium: Expanded in-depth technical essay, thorough explanation of trade-offs, structured sections with code/architecture considerations.
- x: Punchy, under 280 characters, immediate technical insight, 0 hashtags, 0 decorative emojis.
- image_prompt: Clean visual prompt describing an architectural diagram, flowchart, or conceptual schematic visual for this topic.

Source Content ({original.platform.upper()}):
{original.content}
"""
        response_text = self.llm.generate(
            messages=[{"role": "user", "content": prompt}],
            system_prompt="You are an expert technical content adaptation specialist converting engineering ideas across formats.",
            temperature=0.7
        )

        cleaned_text = response_text.strip()
        if target == "linkedin":
            extracted = self._extract_section(response_text, "1. LinkedIn Post") or self._extract_section(response_text, "LinkedIn Post")
            if extracted:
                cleaned_text = extracted
        elif target == "medium":
            extracted = self._extract_section(response_text, "2. Expanded Medium Article") or self._extract_section(response_text, "Expanded Medium Article")
            if extracted:
                cleaned_text = extracted
        elif target == "x":
            extracted = self._extract_section(response_text, "3. Condensed X (Twitter) Post") or self._extract_section(response_text, "Condensed X")
            if extracted:
                cleaned_text = extracted[:280]
            else:
                cleaned_text = self._apply_reply_quality_gate(cleaned_text)[:280]
        elif target == "image_prompt":
            extracted = self._extract_section(response_text, "4. Cover Image Generation Prompt") or self._extract_section(response_text, "Cover Image")
            if extracted:
                cleaned_text = extracted

        new_draft = Draft(
            platform=target,
            type=f"adapted_from_{original.platform}",
            status="draft",
            content=cleaned_text.strip(),
            source_ref=original.source_ref or f"Adapted from Draft #{original.id}"
        )
        db.add(new_draft)
        db.commit()
        db.refresh(new_draft)

        logger.info(f"Adapted Draft #{original.id} ({original.platform}) -> New Draft #{new_draft.id} ({target})")
        return {
            "status": "success",
            "original_id": original.id,
            "new_draft_id": new_draft.id,
            "target_platform": target,
            "content": new_draft.content
        }

    def polish_draft_tone(
        self,
        draft_id: int,
        tone: str,
        db: Session
    ) -> Dict[str, Any]:
        """Refines and polishes an existing draft's tone (concise, research_grade, contrarian)."""
        original = db.query(Draft).filter(Draft.id == draft_id).first()
        if not original:
            raise ValueError(f"Draft #{draft_id} not found")

        valid_tones = ["concise", "research_grade", "contrarian"]
        selected_tone = tone.lower().strip()
        if selected_tone not in valid_tones:
            raise ValueError(f"Invalid tone '{selected_tone}'. Must be one of {valid_tones}")

        tone_instructions = {
            "concise": "Trim all fluff, eliminate filler phrases and passive voice, maximize information density, and sharpen the core technical thesis.",
            "research_grade": "Deepen technical and algorithmic rigor, reference production tradeoffs and system benchmarks, and elevate peer credibility.",
            "contrarian": "Reframe around an unconventional, anti-hype counter-narrative; challenge industry assumptions while grounding the argument in engineering reality."
        }

        prompt = f"""You are the CONTENT AGENT for Prince's personal AI team.
Prince's technical niches: {', '.join(TECH_NICHES)}.

Polish this existing {original.platform.upper()} draft according to the requested tone:
Tone: {selected_tone.upper()}
Guideline: {tone_instructions[selected_tone]}

Original Draft ({original.platform.upper()}):
{original.content}

Rules:
- Preserve platform guidelines (6-part structure if original LinkedIn post, <280 chars if X, 0 hashtags/emojis if reply).
- Output the polished draft text directly.
"""
        response_text = self.llm.generate(
            messages=[{"role": "user", "content": prompt}],
            system_prompt="You are an expert editorial engineer polishing technical prose for maximum impact.",
            temperature=0.65
        )

        cleaned_text = response_text.strip()
        if "reply" in (original.type or "").lower():
            cleaned_text = self._apply_reply_quality_gate(cleaned_text)
        if original.platform == "x" and len(cleaned_text) > 280:
            cleaned_text = self._extract_section(response_text, "3. Condensed X (Twitter) Post") or cleaned_text[:280]

        new_draft = Draft(
            platform=original.platform,
            type=f"polished_{selected_tone}",
            status="draft",
            content=cleaned_text,
            source_ref=original.source_ref or f"Polished from Draft #{original.id}"
        )
        db.add(new_draft)
        db.commit()
        db.refresh(new_draft)

        logger.info(f"Polished Draft #{original.id} ({selected_tone}) -> New Draft #{new_draft.id}")
        return {
            "status": "success",
            "original_id": original.id,
            "new_draft_id": new_draft.id,
            "tone": selected_tone,
            "content": new_draft.content
        }
