# 🤖 Prince AI Team - Personal Multi-Agent AI Assistant

**Prince AI Team** is a local-first multi-agent AI assistant built according to [SPEC.md](./SPEC.md) for **Prince** ([@p4prince2](https://github.com/p4prince2)).

It coordinates a squad of specialized AI agents across daily engineering work, GATE preparation, GitHub repository audits, and high-impact technical content creation.

Built with **FastAPI**, **Jinja2 + HTMX**, and **SQLAlchemy + SQLite**, running **100% locally and privately for free** using **Ollama** (`llama3.2` / `qwen3` / `llama3.3`) with zero required API keys.

---

## 🏛️ System Architecture

```
                                  ┌───────────────────────────────┐
                                  │     FastAPI + HTMX Dashboard  │
                                  │ (Chat, Tasks, Drafts, Repos,  │
                                  │      Logs & Safety Queue)     │
                                  └───────────────┬───────────────┘
                                                  │
                                                  ▼
                                  ┌───────────────────────────────┐
                                  │       Supervisor Agent        │
                                  │  (Intent Planning, Routing &  │
                                  │      Executive Synthesis)     │
                                  └───────────────┬───────────────┘
                                                  │
                 ┌────────────────────────────────┼───────────────────────────────┐
                 ▼                                ▼                               ▼
      ┌─────────────────────┐          ┌─────────────────────┐         ┌─────────────────────┐
      │    Content Agent    │          │    GitHub Agent     │         │  Daily Work Agent   │
      │  (Original 6-part   │          │  (Structure Audit,  │         │   (GATE Prep & AI   │
      │   Posts & Replies)  │          │  Tests & CI Review) │         │  Tasks & Reminders) │
      └──────────┬──────────┘          └──────────┬──────────┘         └──────────┬──────────┘
                 │                                │                               │
                 └────────────────────────────────┼───────────────────────────────┘
                                                  │
                                  ┌───────────────┴───────────────┐
                                  ▼                               ▼
                   ┌─────────────────────────────┐  ┌─────────────────────────────┐
