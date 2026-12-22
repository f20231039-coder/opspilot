---
title: OpsPilot API
emoji: 🛫
colorFrom: gray
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
license: mit
short_description: Live backend for the OpsPilot multi-agent demo
---

# OpsPilot API (live demo backend)

The FastAPI backend of [OpsPilot](REPO_URL), a multi-agent ops assistant whose actions run only after a
person approves them. The website calls this Space when "Run live" is switched on.

This public copy is limited on purpose:

- **Run caps:** a fixed number of live runs per day across everyone, and a few per visitor per hour.
- **GitHub is simulated:** approving an action shows the full approval flow, but no real issue is opened.
- **Free models only:** Gemini free tier; no paid fallback.
- **Demo users stand in for sign-in.** Orbit Labs and Kestrel Pay are made-up companies.

Data: Pydantic documentation (MIT); RBI circulars (public); Olist orders, [Brazilian E-Commerce Public
Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce),
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/); synthetic tables.
