"""Idempotent reference data: AI topic taxonomy, default AI-ecosystem sources, bootstrap admin.

Run with `python -m app.core.seed`. This is configuration, not content: every item in AI Pulse comes from live
ingestion of the sources below (or from test fixtures under tests/). All feeds were verified to be reachable,
free and keyless; sources that need credentials are created disabled until the credential is configured.
"""

import asyncio
import logging

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import func, select

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import Category, Source, User, UserPreferences

logger = logging.getLogger(__name__)

CATEGORIES = [
    ("Large Language Models", "llms", "Language models, capabilities, prompting and fine-tuning"),
    ("Model Releases", "model-releases", "New and updated models from labs and open-source developers"),
    ("Research", "research", "Papers, new architectures and research results"),
    ("Reasoning", "reasoning", "Reasoning, planning, math and test-time compute"),
    ("AI Agents", "agents", "Agents, tool use, computer use and MCP"),
    ("Developer Tools", "developer-tools", "APIs, SDKs, coding assistants, frameworks and inference engines"),
    ("Open Source", "open-source", "Open-weight models, datasets and open-source AI projects"),
    ("Vision & Multimodal", "multimodal", "Image, video, audio, speech and multimodal models"),
    ("Robotics", "robotics", "Robots, embodied AI and autonomous systems"),
    ("Reinforcement Learning", "reinforcement-learning", "RL, RLHF, reward modelling and self-play"),
    ("Infrastructure & Chips", "infrastructure", "GPUs, accelerators, data centers, cloud and inference optimization"),
    ("Business & Funding", "business", "Funding, acquisitions, partnerships, leadership and company news"),
    ("Products", "products", "AI products and features for consumers and businesses"),
    ("Policy & Regulation", "policy", "Regulation, government action, copyright and legal cases"),
    ("Safety & Alignment", "safety", "Alignment, evaluations, interpretability and responsible AI"),
    ("Security & Privacy", "security", "AI security, jailbreaks, misuse and data privacy"),
]

# Default fetch interval (minutes) and editorial authority by source kind.
_INTERVAL = {"official": 10, "publication": 15, "research": 120, "researcher": 30, "newsletter": 60, "video": 60,
             "social": 30, "community": 30, "podcast": 360, "developer": 60, "registry": 180}
_AUTHORITY = {"official": 90, "publication": 70, "research": 75, "researcher": 70, "newsletter": 60, "video": 55,
              "social": 45, "community": 40, "podcast": 50, "developer": 80, "registry": 70}


def S(name, feed, kind, *, site=None, org=None, person=None, authority=None, interval=None, ai_filter=False,
      type="rss", config=None, active=True, country=None):
    return dict(name=name, feed_url=feed, kind=kind, website_url=site, organization=org, person=person,
                authority=authority or _AUTHORITY[kind], fetch_interval_minutes=interval or _INTERVAL[kind],
                ai_filter=ai_filter, source_type=type, config=config or {}, is_active=active, country=country)


def YT(name, channel_id, *, org=None, person=None, ai_filter=False, authority=None):
    return S(name, f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}", "video",
             site=f"https://www.youtube.com/channel/{channel_id}", org=org, person=person, ai_filter=ai_filter, authority=authority)


def BSKY(name, handle, person):
    return S(f"{name} (Bluesky)", f"https://bsky.app/profile/{handle}/rss", "social", site=f"https://bsky.app/profile/{handle}",
             person=person, ai_filter=True)


def REL(name, repo, *, skip=r"(alpha|beta|nightly|\brc\d*|-rc|dev\d*|\.dev|preview|canary)"):
    return S(f"{name} releases", f"https://github.com/{repo}/releases.atom", "developer", site=f"https://github.com/{repo}",
             org=name, config={"title_prefix": name, "skip_title_regex": skip, "content_type": "tool_update",
                               "section": "developer-tools"})


SOURCES = [
    # Official lab and company news
    S("OpenAI News", "https://openai.com/news/rss.xml", "official", site="https://openai.com/news", org="OpenAI"),
    S("Anthropic News", "https://www.anthropic.com/sitemap.xml", "official", site="https://www.anthropic.com/news",
      org="Anthropic", type="sitemap", config={"path_prefix": "/news/", "strip_title_suffix": "\\ Anthropic"}),
    S("Google DeepMind Blog", "https://deepmind.google/blog/rss.xml", "official", site="https://deepmind.google/discover/blog/", org="Google DeepMind"),
    S("Google Research Blog", "https://research.google/blog/rss/", "official", site="https://research.google/blog/", org="Google"),
    S("Google AI Blog", "https://blog.google/technology/ai/rss/", "official", site="https://blog.google/technology/ai/", org="Google"),
    S("Microsoft Research", "https://www.microsoft.com/en-us/research/feed/", "official", site="https://www.microsoft.com/en-us/research/", org="Microsoft", ai_filter=True),
    S("Meta Engineering – AI", "https://engineering.fb.com/category/ai-research/feed/", "official", site="https://engineering.fb.com", org="Meta"),
    S("NVIDIA Blog", "https://blogs.nvidia.com/feed/", "official", site="https://blogs.nvidia.com", org="NVIDIA", ai_filter=True),
    S("NVIDIA Technical Blog", "https://developer.nvidia.com/blog/feed/", "official", site="https://developer.nvidia.com/blog", org="NVIDIA", interval=30),
    S("Hugging Face Blog", "https://huggingface.co/blog/feed.xml", "official", site="https://huggingface.co/blog", org="Hugging Face"),
    S("Apple Machine Learning Research", "https://machinelearning.apple.com/rss.xml", "official", site="https://machinelearning.apple.com", org="Apple"),
    S("AWS Machine Learning Blog", "https://aws.amazon.com/blogs/machine-learning/feed/", "official", site="https://aws.amazon.com/blogs/machine-learning/", org="Amazon", authority=70),
    S("xAI News", "https://spacexsi.com/sitemap.xml", "official", site="https://spacexsi.com/news", org="xAI", type="sitemap",
      config={"path_prefix": "/news/"}),
    S("DeepSeek API News", "https://api-docs.deepseek.com/sitemap.xml", "official", site="https://api-docs.deepseek.com/news/", org="DeepSeek",
      type="sitemap", config={"path_prefix": "/news/", "strip_title_suffix": "| DeepSeek API Docs"}),
    # Research organizations
    S("BAIR Blog", "https://bair.berkeley.edu/blog/feed.xml", "research", site="https://bair.berkeley.edu/blog/", org="UC Berkeley", interval=360),
    S("MIT News – AI", "https://news.mit.edu/rss/topic/artificial-intelligence2", "publication", site="https://news.mit.edu/topic/artificial-intelligence2", authority=75),
    # Publications
    S("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/", "publication", site="https://techcrunch.com/category/artificial-intelligence/", authority=75),
    S("The Verge AI", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml", "publication", site="https://www.theverge.com/ai-artificial-intelligence", authority=75),
    S("MIT Technology Review AI", "https://www.technologyreview.com/topic/artificial-intelligence/feed", "publication", site="https://www.technologyreview.com/topic/artificial-intelligence/", authority=80),
    S("Ars Technica AI", "https://arstechnica.com/ai/feed/", "publication", site="https://arstechnica.com/ai/", authority=75),
    S("Wired AI", "https://www.wired.com/feed/tag/ai/latest/rss", "publication", site="https://www.wired.com/tag/artificial-intelligence/", authority=75),
    S("The Guardian AI", "https://www.theguardian.com/technology/artificialintelligenceai/rss", "publication", site="https://www.theguardian.com/technology/artificialintelligenceai", authority=75),
    S("IEEE Spectrum AI", "https://spectrum.ieee.org/feeds/topic/artificial-intelligence.rss", "publication", site="https://spectrum.ieee.org/topic/artificial-intelligence/", authority=75),
    S("The Decoder", "https://the-decoder.com/feed/", "publication", site="https://the-decoder.com", authority=60),
    S("MarkTechPost", "https://www.marktechpost.com/feed/", "publication", site="https://www.marktechpost.com", authority=50),
    S("SiliconANGLE AI", "https://siliconangle.com/category/ai/feed/", "publication", site="https://siliconangle.com/category/ai/", authority=55),
    S("ZDNET AI", "https://www.zdnet.com/topic/artificial-intelligence/rss.xml", "publication", site="https://www.zdnet.com/topic/artificial-intelligence/", authority=55, ai_filter=True),
    S("Analytics India Magazine", "https://analyticsindiamag.com/feed/", "publication", site="https://analyticsindiamag.com", authority=50, country="IN"),
    S("TLDR AI", "https://tldr.tech/api/rss/ai", "newsletter", site="https://tldr.tech/ai", authority=45),
    # Researchers and newsletters
    S("Andrej Karpathy", "https://karpathy.bearblog.dev/feed/", "researcher", site="https://karpathy.bearblog.dev", person="Andrej Karpathy", authority=85),
    S("Simon Willison", "https://simonwillison.net/atom/entries/", "researcher", site="https://simonwillison.net", person="Simon Willison", authority=75),
    S("Sebastian Raschka – Ahead of AI", "https://magazine.sebastianraschka.com/feed", "researcher", site="https://magazine.sebastianraschka.com", person="Sebastian Raschka", authority=75),
    S("Import AI (Jack Clark)", "https://importai.substack.com/feed", "newsletter", site="https://importai.substack.com", person="Jack Clark", authority=75),
    S("Interconnects (Nathan Lambert)", "https://www.interconnects.ai/feed", "researcher", site="https://www.interconnects.ai", person="Nathan Lambert", authority=75),
    S("One Useful Thing (Ethan Mollick)", "https://www.oneusefulthing.org/feed", "researcher", site="https://www.oneusefulthing.org", person="Ethan Mollick", authority=70),
    S("Gary Marcus", "https://garymarcus.substack.com/feed", "researcher", site="https://garymarcus.substack.com", person="Gary Marcus", authority=60),
    S("Latent Space", "https://www.latent.space/feed", "newsletter", site="https://www.latent.space", person="swyx", authority=65),
    S("Dwarkesh Patel", "https://www.dwarkesh.com/feed", "newsletter", site="https://www.dwarkesh.com", person="Dwarkesh Patel", authority=65),
    S("Don't Worry About the Vase (Zvi)", "https://thezvi.substack.com/feed", "newsletter", site="https://thezvi.substack.com", person="Zvi Mowshowitz", ai_filter=True),
    S("Eugene Yan", "https://eugeneyan.com/rss/", "researcher", site="https://eugeneyan.com", person="Eugene Yan", authority=65),
    S("Hamel Husain", "https://hamel.dev/index.xml", "researcher", site="https://hamel.dev", person="Hamel Husain", authority=65),
    S("fast.ai", "https://www.fast.ai/index.xml", "researcher", site="https://www.fast.ai", person="Jeremy Howard", authority=65),
    S("Answer.AI", "https://www.answer.ai/index.xml", "researcher", site="https://www.answer.ai", org="Answer.AI", authority=60),
    S("Chip Huyen", "https://huyenchip.com/feed.xml", "researcher", site="https://huyenchip.com", person="Chip Huyen", authority=65, interval=360),
    # Video
    YT("Andrej Karpathy (YouTube)", "UCXUPKJO5MZQN11PqgIvyuvQ", person="Andrej Karpathy", authority=85),
    YT("Yannic Kilcher", "UCZHmQk67mSJgfCCTn7xBfew", person="Yannic Kilcher"),
    YT("Two Minute Papers", "UCbfYPyITQ-7l4upoX8nvctg", person="Károly Zsolnai-Fehér"),
    YT("AI Explained", "UCNJ1Ymd5yFuUPtn21xtRbbw"),
    YT("Machine Learning Street Talk", "UCMLtBahI5DMrt0NPvDSoIRQ"),
    YT("DeepLearning.AI", "UCcIXc5mJsHVYTZR1maL5l9w", org="DeepLearning.AI", person="Andrew Ng"),
    YT("Google DeepMind (YouTube)", "UCP7jMXSY2xbc3KCAE0MHQ-A", org="Google DeepMind", authority=80),
    YT("OpenAI (YouTube)", "UCXZCJLdBC09xxGZ6gcdrc6A", org="OpenAI", authority=80),
    YT("Anthropic (YouTube)", "UCrDwWp7EBBv4NwvScIpBDOA", org="Anthropic", authority=80),
    YT("Hugging Face (YouTube)", "UCHlNU7kIZhRgSbhHvFoy72w", org="Hugging Face"),
    YT("NVIDIA (YouTube)", "UCHuiy8bXnmK5nisYHUd1J5g", org="NVIDIA", ai_filter=True),
    YT("Google for Developers", "UC_x5XG1OV2P6uZZ5FSM9Ttw", org="Google", ai_filter=True),
    YT("Dwarkesh Patel (YouTube)", "UCXl4i9dYBrFOabk0xGmbkRA", person="Dwarkesh Patel", ai_filter=True),
    YT("Lex Fridman", "UCSHZKyawb77ixDdsGog4iWA", person="Lex Fridman", ai_filter=True),
    YT("Latent Space (YouTube)", "UCxBcwypKK-W3GHd_RZ9FZrQ"),
    YT("Umar Jamil", "UCtAcpQcYerN8xxZJYTfWBMw", person="Umar Jamil"),
    YT("Sam Witteveen", "UC55ODQSvARtgSyc8ThfiepQ", person="Sam Witteveen"),
    YT("bycloud", "UCgfe2ooZD3VJPB6aJAnuQng"),
    YT("Matthew Berman", "UCawZsQWqfGSbCI5yjkdVkTA", person="Matthew Berman", authority=45),
    YT("3Blue1Brown", "UCYO_jab_esuFRV4b17AJtAw", person="Grant Sanderson", ai_filter=True),
    # Social (Bluesky is free and open; X needs a paid API token)
    BSKY("Simon Willison", "simonwillison.net", "Simon Willison"),
    BSKY("Ethan Mollick", "emollick.bsky.social", "Ethan Mollick"),
    BSKY("Nathan Lambert", "natolambert.bsky.social", "Nathan Lambert"),
    BSKY("Melanie Mitchell", "melaniemitchell.bsky.social", "Melanie Mitchell"),
    BSKY("Margaret Mitchell", "mmitchell.bsky.social", "Margaret Mitchell"),
    BSKY("Gary Marcus", "garymarcus.bsky.social", "Gary Marcus"),
    BSKY("Hamel Husain", "hamel.bsky.social", "Hamel Husain"),
    S("AI researchers on X", "https://x.com#ai-researchers", "social", site="https://x.com", type="x", active=bool(settings.X_BEARER_TOKEN),
      config={"usernames": ["karpathy", "ylecun", "sama", "demishassabis", "AndrewYNg", "fchollet", "DrJimFan", "JeffDean",
                            "hardmaru", "rasbt", "simonw", "emollick", "natolambert", "swyx", "OpenAI", "AnthropicAI",
                            "GoogleDeepMind", "AIatMeta", "MistralAI", "deepseek_ai", "Alibaba_Qwen", "huggingface"]}),
    # Community
    S("Hacker News (100+ points)", "https://hnrss.org/frontpage?points=100", "community", site="https://news.ycombinator.com", ai_filter=True),
    S("Lobsters – AI", "https://lobste.rs/t/ai.rss", "community", site="https://lobste.rs/t/ai", ai_filter=True),
    # Podcasts
    S("No Priors", "https://feeds.megaphone.fm/nopriors", "podcast", site="https://www.nopriors.ai"),
    S("Practical AI", "https://changelog.com/practicalai/feed", "podcast", site="https://changelog.com/practicalai"),
    S("Lex Fridman Podcast", "https://lexfridman.com/feed/podcast/", "podcast", site="https://lexfridman.com/podcast/", ai_filter=True),
    # Research papers
    S("Hugging Face Daily Papers", "https://huggingface.co/papers", "research", site="https://huggingface.co/papers", type="hf_papers",
      interval=60, authority=75),
    S("arXiv – cs.CL / cs.LG / cs.AI / cs.CV / cs.RO", "https://arxiv.org#latest", "research", site="https://arxiv.org", type="arxiv",
      active=False, config={"categories": ["cs.CL", "cs.LG", "cs.AI", "cs.CV", "cs.RO"], "max_results": 50}),
    # Developer tools
    REL("Claude Code", "anthropics/claude-code"),
    REL("OpenAI Codex CLI", "openai/codex"),
    REL("Gemini CLI", "google-gemini/gemini-cli"),
    REL("OpenAI Agents SDK", "openai/openai-agents-python"),
    REL("LangChain", "langchain-ai/langchain"),
    REL("LangGraph", "langchain-ai/langgraph"),
    REL("LlamaIndex", "run-llama/llama_index"),
    REL("vLLM", "vllm-project/vllm"),
    REL("SGLang", "sgl-project/sglang"),
    REL("Ollama", "ollama/ollama"),
    REL("Hugging Face Transformers", "huggingface/transformers"),
    REL("Model Context Protocol", "modelcontextprotocol/modelcontextprotocol"),
    REL("CrewAI", "crewAIInc/crewAI"),
    REL("DSPy", "stanfordnlp/dspy"),
    REL("Qdrant", "qdrant/qdrant"),
    REL("pgvector", "pgvector/pgvector"),
    S("Cursor changelog", "https://www.cursor.com/changelog/rss.xml", "developer", site="https://www.cursor.com/changelog", org="Cursor",
      config={"title_prefix": "Cursor:", "content_type": "tool_update", "section": "developer-tools"}),
    S("GitHub Copilot changelog", "https://github.blog/changelog/label/copilot/feed/", "developer", site="https://github.blog/changelog/label/copilot/",
      org="GitHub", config={"content_type": "tool_update", "section": "developer-tools"}),
    # Registries and open-source trackers
    S("OpenRouter model registry", "https://openrouter.ai/api/v1/models", "registry", site="https://openrouter.ai/models", type="openrouter"),
    S("Hugging Face – lab model releases", "https://huggingface.co/models#labs", "registry", site="https://huggingface.co/models", type="hf_models",
      config={"authors": ["deepseek-ai", "mistralai", "meta-llama", "Qwen", "google", "microsoft", "nvidia", "openai", "allenai",
                          "ibm-granite", "moonshotai", "zai-org", "MiniMaxAI", "CohereLabs", "HuggingFaceTB", "black-forest-labs",
                          "stabilityai", "apple", "amazon", "baidu", "tencent", "LiquidAI"],
              "developer_names": {"deepseek-ai": "DeepSeek", "mistralai": "Mistral AI", "meta-llama": "Meta", "Qwen": "Alibaba Qwen",
                                  "google": "Google", "microsoft": "Microsoft", "nvidia": "NVIDIA", "openai": "OpenAI",
                                  "allenai": "Ai2", "ibm-granite": "IBM", "moonshotai": "Moonshot AI", "zai-org": "Zhipu AI",
                                  "MiniMaxAI": "MiniMax", "CohereLabs": "Cohere", "HuggingFaceTB": "Hugging Face",
                                  "black-forest-labs": "Black Forest Labs", "stabilityai": "Stability AI", "apple": "Apple",
                                  "amazon": "Amazon", "baidu": "Baidu", "tencent": "Tencent", "LiquidAI": "Liquid AI"},
              "per_org": 10}),
    S("GitHub – trending AI repositories", "https://api.github.com/search/repositories#ai", "registry", site="https://github.com/topics/llm",
      type="github_search", config={"queries": ["topic:llm", "topic:ai-agents", "topic:large-language-models", "topic:generative-ai",
                                                 "topic:mcp", "topic:rag", "topic:machine-learning"], "created_within_days": 30,
                                     "min_stars_announce": 300}),
    S("Hugging Face – trending models & datasets", "https://huggingface.co/api/models#trending", "registry", site="https://huggingface.co/models?sort=trending",
      type="hf_trending", interval=120),
]

# Optional keyed news APIs, filtered to AI. Created disabled until the key is set.
API_SOURCES = [
    S("NewsAPI – AI", "https://newsapi.org#ai", "publication", type="newsapi", active=bool(settings.NEWS_API_KEY), ai_filter=True,
      config={"endpoint": "everything", "params": {"q": "\"artificial intelligence\" OR LLM OR OpenAI OR Anthropic", "language": "en", "sortBy": "publishedAt"}}),
    S("GNews – AI", "https://gnews.io#ai", "publication", type="gnews", active=bool(settings.GNEWS_API_KEY), ai_filter=True,
      config={"endpoint": "search", "params": {"q": "\"artificial intelligence\" OR LLM"}}),
    S("The Guardian Open Platform – AI", "https://open-platform.theguardian.com#ai", "publication", type="guardian",
      active=bool(settings.GUARDIAN_API_KEY), config={"params": {"tag": "technology/artificialintelligenceai"}}),
]


async def seed(*, with_sources: bool = True) -> None:
    async with SessionLocal() as db:
        existing = set((await db.execute(select(Category.slug))).scalars())
        for name, slug, desc in CATEGORIES:
            if slug not in existing:
                db.add(Category(name=name, slug=slug, description=desc))

        if with_sources and not (await db.execute(select(func.count()).select_from(Source))).scalar_one():
            for spec in SOURCES + API_SOURCES:
                db.add(Source(language="en", **spec))

        if settings.ADMIN_EMAIL and settings.ADMIN_PASSWORD:
            # Validate with the same rules as /auth/login so the bootstrap admin can actually sign in.
            try:
                email = validate_email(settings.ADMIN_EMAIL, check_deliverability=False).normalized.lower()
            except EmailNotValidError as exc:
                raise SystemExit(f"ADMIN_EMAIL is not a valid sign-in address: {exc}") from exc
            admin = (await db.execute(select(User).where(func.lower(User.email) == email))).scalar_one_or_none()
            if admin is None:
                admin = User(name="Administrator", email=email, password_hash=hash_password(settings.ADMIN_PASSWORD), role="admin")
                db.add(admin)
                await db.flush()
                db.add(UserPreferences(user_id=admin.id))
            elif admin.role != "admin":
                admin.role = "admin"
        await db.commit()
    logger.info("seed complete")


if __name__ == "__main__":
    asyncio.run(seed())
