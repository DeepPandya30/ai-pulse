"""Deterministic, extractive implementation of every AI task, specialised for AI-industry content.

It only selects and rearranges text from its inputs, so it cannot hallucinate. Quality is lower than a
language model's: summaries are extractive, entities come from an AI-ecosystem gazetteer plus model-name and
capitalization rules, and tasks that need real understanding (paper method/limitations, "why it matters"
notes, conflicting-claim detection) are left empty rather than guessed. Outputs carry the model name
`heuristic-v1`.
"""

import re
from collections import Counter

from app.services.ai.llm import ArticleInput, LLMError, LLMResult, NewsAIProvider, PaperInput, SourceDoc
from app.services.ai.schemas import (
    AnswerPoint,
    ArticleAnalysis,
    AssistantAnswer,
    BriefingNarrative,
    CategoryAssignment,
    Emphasis,
    Entity,
    PaperAnalysis,
    SharedFact,
    SingleSourceClaim,
    StoryComparison,
)

MODEL = "heuristic-v1"
VERSION = "heuristic-v1"

_SENT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'“])")
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9'&.-]*[A-Za-z0-9]|[A-Za-z]")

STOPWORDS = set(
    """a about above after again against all also am an and any are as at be because been before being below
    between both but by can could did do does doing down during each few for from further had has have having he
    her here hers herself him himself his how i if in into is it its itself just me more most my myself no nor not
    now of off on once only or other our ours out over own same she should so some such than that the their theirs
    them themselves then there these they this those through to too under until up very was we were what when where
    which while who whom why will with would you your yours said says say new year years one two first last week
    told according per amid could may might us like get got make made many much since still back way well even
    including including whether being people time day days today yesterday monday tuesday wednesday thursday friday
    saturday sunday month months report reports reported news latest update live""".split()
)

CATEGORY_LEXICON: dict[str, list[str]] = {
    "llms": ["language model", "llm", "gpt", "chatbot", "context window", "tokens", "prompt", "fine-tun",
             "instruction", "claude", "gemini", "llama", "qwen", "deepseek", "mistral"],
    "model-releases": ["introducing", "releases", "released", "launches", "launched", "now available", "new model",
                       "model card", "open-weight", "open weights", "weights", "available in the api", "preview",
                       "general availability", "checkpoint"],
    "research": ["paper", "arxiv", "researchers", "we propose", "we introduce", "we present", "study", "state-of-the-art",
                 "dataset", "experiments", "outperforms", "ablation", "theorem", "novel"],
    "reasoning": ["reasoning", "chain-of-thought", "chain of thought", "thinking", "test-time compute", "math",
                  "olympiad", "proof", "planning"],
    "agents": ["agent", "agents", "agentic", "autonomous", "tool use", "tool-use", "computer use", "mcp",
               "model context protocol", "workflow automation", "multi-agent"],
    "developer-tools": ["api", "sdk", "developer", "developers", "coding", "code", "ide", "cli", "framework",
                        "library", "release notes", "changelog", "copilot", "cursor", "claude code", "codex",
                        "langchain", "llamaindex", "vllm", "ollama", "pytorch", "vector database"],
    "open-source": ["open source", "open-source", "open-weight", "open weights", "apache 2.0", "mit license",
                    "github", "hugging face", "permissive license", "community"],
    "multimodal": ["vision", "image", "video", "audio", "speech", "multimodal", "text-to-image", "text-to-video",
                   "diffusion", "voice", "computer vision", "ocr"],
    "robotics": ["robot", "robots", "robotics", "humanoid", "embodied", "manipulation", "self-driving",
                 "autonomous driving", "drone"],
    "reinforcement-learning": ["reinforcement learning", "rlhf", "reward model", "policy optimization", "grpo",
                               "ppo", "rl training", "self-play"],
    "infrastructure": ["gpu", "gpus", "chip", "chips", "data center", "datacenter", "compute", "tpu", "inference",
                       "training cluster", "hbm", "semiconductor", "cloud", "gigawatt", "megawatt", "supercomputer",
                       "accelerator", "nvidia", "amd", "blackwell"],
    "business": ["funding", "raises", "raised", "valuation", "acquire", "acquires", "acquisition", "investment",
                 "investors", "series a", "series b", "series c", "ipo", "revenue", "partnership", "partners with",
                 "deal", "ceo", "hires", "steps down", "layoffs", "startup"],
    "products": ["launch", "app", "feature", "users", "consumer", "rollout", "rolling out", "subscription",
                 "pricing", "assistant", "chatgpt", "available to"],
    "policy": ["regulation", "regulators", "law", "legislation", "government", "congress", "senate", "parliament",
               "executive order", "copyright", "lawsuit", "court", "antitrust", "ai act", "policy", "ban", "export controls"],
    "safety": ["safety", "alignment", "misalignment", "evaluation", "evals", "red team", "red-teaming",
               "interpretability", "catastrophic", "responsible ai", "guardrails", "frontier risk", "oversight"],
    "security": ["security", "vulnerability", "jailbreak", "prompt injection", "attack", "hacked", "malware",
                 "breach", "cyber", "deepfake", "privacy", "exploit", "phishing"],
}

# Feed "section" hints and source kinds that map to a topic.
SECTION_HINTS = {slug: slug for slug in CATEGORY_LEXICON} | {
    "research": "research", "papers": "research", "tools": "developer-tools", "developer": "developer-tools",
    "chips": "infrastructure", "hardware": "infrastructure", "funding": "business", "startups": "business",
    "regulation": "policy", "alignment": "safety",
}

GAZETTEER: dict[str, str] = {}


def _add(kind: str, names: str) -> None:
    for n in names.split("|"):
        GAZETTEER[n.strip()] = kind


_add("organization", "OpenAI|Anthropic|Google DeepMind|DeepMind|Google|Alphabet|Meta|Meta AI|Microsoft|Nvidia|"
     "Hugging Face|Mistral AI|DeepSeek|xAI|Alibaba|Apple|Amazon|AWS|IBM|Cohere|Perplexity|Stability AI|Midjourney|"
     "Runway|Character.AI|AI21 Labs|Databricks|Snowflake|Scale AI|Together AI|Groq|Cerebras|SambaNova|AMD|Intel|TSMC|"
     "Arm|Qualcomm|Samsung|Baidu|Tencent|ByteDance|Moonshot AI|Zhipu AI|MiniMax|Allen Institute for AI|Ai2|"
     "EleutherAI|LAION|Anysphere|Cognition|Replit|GitHub|Vercel|LangChain|LlamaIndex|Pinecone|Weaviate|Qdrant|"
     "Figure AI|Physical Intelligence|Tesla|Boston Dynamics|Safe Superintelligence|Thinking Machines Lab|Reka|"
     "Liquid AI|Sakana AI|Salesforce|Oracle|CoreWeave|Lambda|Crusoe|Stanford|MIT|UC Berkeley|Carnegie Mellon|"
     "Epoch AI|METR|Apollo Research|AI Security Institute|AI Safety Institute|European Commission|European Union|"
     "Federal Trade Commission|FTC|Department of Commerce|White House|Mila|Inflection AI|Adept|Harvey|Glean|"
     "ElevenLabs|Black Forest Labs|Luma AI|Pika|Suno|Krea|Poolside|Magic|Sierra|Decagon|Lovable|Windsurf")
_add("person", "Sam Altman|Dario Amodei|Daniela Amodei|Demis Hassabis|Sundar Pichai|Satya Nadella|Mark Zuckerberg|"
     "Jensen Huang|Elon Musk|Yann LeCun|Geoffrey Hinton|Yoshua Bengio|Andrej Karpathy|Ilya Sutskever|Fei-Fei Li|"
     "Andrew Ng|Mustafa Suleyman|Greg Brockman|Mira Murati|Jan Leike|Arthur Mensch|Liang Wenfeng|Jeff Dean|"
     "Noam Shazeer|François Chollet|Simon Willison|Ethan Mollick|Nathan Lambert|Sebastian Raschka|Gary Marcus|"
     "Jack Clark|Chris Olah|Lilian Weng|Alexandr Wang|Aravind Srinivas|Kevin Scott|Lisa Su|Jakub Pachocki|"
     "Mark Chen|Kevin Weil|Fidji Simo|Koray Kavukcuoglu|Oriol Vinyals|Percy Liang|Chelsea Finn|Sergey Levine|"
     "Pieter Abbeel|Jim Fan|Jason Wei|Hamel Husain|Jeremy Howard|Chip Huyen|Eugene Yan|Dwarkesh Patel|Lex Fridman|"
     "Yannic Kilcher|Margaret Mitchell|Melanie Mitchell|Timnit Gebru|Stuart Russell|Max Tegmark")
_add("tool", "Cursor|Claude Code|GitHub Copilot|Copilot|Codex|LangChain|LangGraph|LlamaIndex|Model Context Protocol|"
     "MCP|vLLM|Ollama|llama.cpp|Transformers|PyTorch|TensorFlow|JAX|Windsurf|Devin|CrewAI|AutoGen|DSPy|TensorRT-LLM|"
     "SGLang|Triton|Pinecone|Weaviate|Chroma|Qdrant|Milvus|pgvector|LM Studio|Hugging Face Hub|Gradio|Jupyter|"
     "Gemini CLI|Aider|Cline|Zed|Replit Agent|v0|Bolt|Lovable|Jules|Antigravity")
_add("product", "ChatGPT|NotebookLM|Perplexity|Siri|Alexa|Meta AI app|Gemini app|Claude.ai|Copilot Studio|Sora app|"
     "Operator|Deep Research|Atlas|Comet")
_add("chip", "H100|H200|B200|B300|GB200|GB300|Blackwell|Hopper|Rubin|Vera Rubin|MI300X|MI325X|MI355X|MI400|TPU|"
     "Trillium|Ironwood|Trainium|Inferentia|Gaudi|Ascend|Maia|Cerebras WSE|Grace Hopper|DGX|Jetson")
_add("benchmark", "MMLU|MMLU-Pro|GPQA|SWE-bench|SWE-bench Verified|HumanEval|AIME|ARC-AGI|ARC-AGI-2|"
     "Humanity's Last Exam|LMArena|Chatbot Arena|MMMU|GSM8K|HellaSwag|LiveCodeBench|Terminal-Bench|FrontierMath|"
     "OSWorld|tau-bench|BrowseComp|SimpleQA|MATH-500")
_add("dataset", "Common Crawl|ImageNet|The Pile|FineWeb|RedPajama|LAION-5B|C4")
_add("policy", "EU AI Act|AI Act|SB 1047|SB 53|AI Action Plan|Executive Order on AI|GDPR|CHIPS Act|export controls")
_add("country", "United States|US|U.S.|USA|China|UK|U.K.|United Kingdom|India|Japan|France|Germany|Canada|"
     "South Korea|Taiwan|UAE|Saudi Arabia|Singapore|Israel|Russia|Brazil|Australia")

# Model names follow family + version patterns, so they are matched by rule rather than listed.
MODEL_RE = re.compile(
    r"\b(?:GPT-\d[\w.]*(?:[- ](?:mini|nano|pro|turbo|codex|oss(?:-\d+b)?))?"
    r"|o[1-9](?:-(?:mini|pro|preview))?(?=[\s,.;:)])"
    r"|Claude(?: (?:Opus|Sonnet|Haiku|Fable|Mythos))?(?: \d+(?:\.\d+)?)?(?: (?:Opus|Sonnet|Haiku))?"
    r"|Gemini(?: \d+(?:\.\d+)?)?(?: (?:Pro|Flash|Ultra|Nano|Flash-Lite|Deep Think))?"
    r"|Gemma ?\d+[\w.-]*|Llama ?\d+(?:\.\d+)?(?: (?:Scout|Maverick|Behemoth))?|Qwen ?\d+(?:\.\d+)?[\w.-]*"
    r"|DeepSeek[- ](?:V\d[\w.-]*|R\d[\w.-]*|Coder[\w.-]*|Math[\w.-]*)|Grok ?\d+(?:\.\d+)?(?: (?:Heavy|Fast|mini))?"
    r"|Mistral (?:Large|Medium|Small)(?: \d+(?:\.\d+)?)?|Mixtral[\w .-]*?\d+x\d+B|Magistral[\w .-]*|Codestral[\w.-]*"
    r"|Phi-\d[\w.-]*|Kimi[ -]K\d[\w.-]*|GLM-\d[\w.-]*|MiniMax-M\d[\w.-]*|Command [AR][\w+.-]*"
    r"|Sora ?\d?|Veo ?\d(?:\.\d)?|Imagen ?\d|DALL-E ?\d|Stable Diffusion[\w .-]*?\d(?:\.\d)?|FLUX\.\d[\w.-]*"
    r"|Whisper(?:[- ]large[\w.-]*)?|Nemotron[\w .-]*?\d+B|OLMo ?\d*[\w.-]*|Ergo)\b"
)

_GAZ_LOWER = {k.lower(): (k, v) for k, v in GAZETTEER.items() if len(k) > 3}
_GAZ_EXACT = {k: v for k, v in GAZETTEER.items() if len(k) <= 3}
_PROPER_RE = re.compile(r"\b(?:[A-Z][a-zA-Z&'-]+(?:\s+(?:of|and|for|de|&)\s+|\s+)){1,3}[A-Z][a-zA-Z&'-]+\b")
_LEADING_JUNK = {"Sen", "Rep", "Gov", "Mr", "Mrs", "Ms", "Dr", "CEO", "The", "A", "An", "In", "On", "At", "But", "And", "As", "After", "Before", "When", "While", "This",
                 "That", "Its", "His", "Her", "Their", "Our", "New", "Why", "How", "What", "Watch", "Live", "Breaking"}


POSITIVE = set("""gain gains growth surge surges soar soars record boost boosts rise rises rising win wins won success
    successful improve improves improved recovery rally rallies strong breakthrough approve approved approval
    celebrate profit profits beat beats upbeat optimism optimistic expand expands launch launches peace agreement
    deal advances advance benefit benefits relief""".split())
NEGATIVE = set("""fall falls fell drop drops decline declines crash crashes plunge plunges loss losses lose loses
    killed kill kills dead death deaths attack attacks war crisis fears fear concern concerns warn warns warning
    slump weak weakness cut cuts layoffs fraud probe investigation lawsuit sued ban bans bankrupt bankruptcy
    protest protests violence collapse collapses risk risks shortage threat threatens strike strikes disaster
    scandal fine fined arrested arrest outage hack hacked breach injured flood floods""".split())

MAJOR_LABS = {"OpenAI", "Anthropic", "Google DeepMind", "DeepMind", "Google", "Meta", "Meta AI", "Microsoft", "Nvidia",
              "DeepSeek", "xAI", "Mistral AI", "Alibaba", "Apple", "Amazon"}
RELEASE_TERMS = ("introducing", "releases", "released", "launches", "launched", "now available", "unveils",
                 "announces", "debuts", "open-sources", "open sources", "rolls out")
RUMOR_TERMS = ("reportedly", "rumor", "rumour", "leak", "leaked", "sources say", "people familiar", "is said to",
               "according to people", "could soon", "may soon", "in talks")
MARKETING_TERMS = ("revolutionary", "game-changing", "game changer", "best-in-class", "world's most", "unprecedented",
                   "industry-leading", "breakthrough")

# Signals that text is about AI. Strong terms count on their own; weak terms need company.
_AI_STRONG = ("artificial intelligence", "machine learning", "deep learning", "neural network", "language model",
              "llm", "generative ai", "genai", "openai", "anthropic", "deepmind", "hugging face", "chatgpt",
              "transformer model", "diffusion model", "reinforcement learning", "computer vision", "ai model",
              "ai agent", "agentic", "fine-tuning", "fine-tune", "foundation model", "open-weight", "inference",
              "embedding", "rag ", "prompt injection", "mlops", "gpu", "nvidia", "ai safety", "alignment research",
              "grpo", "rlhf", "lora", "mixture of experts", "pretraining", "pre-training", "tokenizer", "transformer",
              "attention mechanism", "distillation", "quantization", "text-to-image", "speech recognition")
_PARAM_SIZE_RE = re.compile(r"\b\d+(?:\.\d+)?\s?[BM]\b(?:[- ]parameter)?", re.I)
_AI_WEAK = (" ai ", " ai,", " ai.", " ai-", "a.i.", "model", "agent", "chatbot", "robot", "neural", "training",
            "dataset", "benchmark", "algorithm", "automation", "copilot", "tokens", "prompt")


def ai_relevance(title: str, text: str) -> float:
    """0..1 estimate of whether an item is about AI. Used to filter general-purpose sources."""
    hay = f" {title} {title} {text} ".lower()
    strong = sum(t in hay for t in _AI_STRONG)
    weak = sum(t in hay for t in _AI_WEAK)
    named = len(MODEL_RE.findall(f"{title} {text}")) + sum(
        1 for k, (name, kind) in _GAZ_LOWER.items() if kind in ("model", "tool", "chip", "benchmark") and k in hay
    )
    sized = 1 if _PARAM_SIZE_RE.search(f"{title} {text}") and "model" in hay else 0
    return min(1.0, 0.45 * strong + 0.15 * weak + 0.35 * min(named, 2) + 0.3 * sized)


def is_ai_relevant(title: str, text: str, threshold: float = 0.45) -> bool:
    return ai_relevance(title, text) >= threshold


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    return [s.strip() for s in _SENT_RE.split(text) if len(s.strip()) > 1]


def take_words(sentences: list[str], max_words: int) -> str:
    """Whole sentences up to max_words; truncates the first sentence if it alone exceeds the limit."""
    out: list[str] = []
    count = 0
    for s in sentences:
        n = len(s.split())
        if count + n > max_words:
            if not out:
                out.append(" ".join(s.split()[:max_words]).rstrip(",;:") + "…")
            break
        out.append(s)
        count += n
    return " ".join(out)


def tokens(text: str) -> list[str]:
    return [w.lower().strip(".'") for w in _WORD_RE.findall(text or "")]


def extract_keywords(title: str, text: str, k: int = 8) -> list[str]:
    def clean(t: str) -> list[str]:
        return [w for w in tokens(t) if w not in STOPWORDS and len(w) > 2 and not w.isdigit()]

    title_words, body_words = clean(title), clean(text)
    counts = Counter(title_words * 2 + body_words)
    # Bigrams must recur in the body (or appear in both title and body) to count as phrases.
    bigrams = Counter(f"{a} {b}" for seq in (title_words, body_words) for a, b in zip(seq, seq[1:], strict=False) if a != b)
    scored = [(w, c) for w, c in bigrams.items() if c >= 2] + list(counts.items())
    scored.sort(key=lambda x: (-x[1], -len(x[0])))
    out: list[str] = []
    for w, _ in scored:
        if any(w in o or o in w for o in out):
            continue
        out.append(w)
        if len(out) >= k:
            break
    return out


def extract_entities(text: str) -> list[Entity]:
    found: dict[str, str] = {}
    for m in MODEL_RE.finditer(text):
        name = m.group(0).strip(" .,-")
        if len(name) >= 2 and name not in found:
            found[name] = "model"
    lower = f" {text.lower()} "
    for key, (name, kind) in _GAZ_LOWER.items():
        if name not in found and re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", lower):
            found[name] = kind
    for key, kind in _GAZ_EXACT.items():
        if key not in found and re.search(rf"(?<![A-Za-z0-9]){re.escape(key)}(?![A-Za-z0-9])", text):
            found[key] = kind
    # Proper-noun runs within sentences only, so "China. Sen. Kevin" never merges.
    for m in (mm for sentence in split_sentences(text) for mm in _PROPER_RE.finditer(sentence)):
        words = m.group(0).strip().split()
        while words and words[0] in _LEADING_JUNK:
            words = words[1:]
        phrase = " ".join(words)
        if len(words) < 2 or phrase in found or any(phrase in f for f in found):
            continue
        found[phrase] = GAZETTEER.get(phrase, "other")
    names = list(found)
    known = [o for o in names if found[o] != "other"]
    result = [
        Entity(name=n, type=found[n])
        for n in names
        # Drop names subsumed by a longer one of the same type ("Claude" when "Claude Opus 5" is present).
        if not any(n != o and o.startswith(n) and found[o] == found[n] for o in names)
        and not (found[n] == "other" and any(k in n for k in known))
    ]
    return result[:20]


def categorize(title: str, text: str, section_hint: str | None, content_type: str | None = None) -> list[CategoryAssignment]:
    hay = f" {title.lower()} {title.lower()} {text.lower()} "
    scores: dict[str, float] = {}
    for slug, terms in CATEGORY_LEXICON.items():
        s = sum(hay.count(t) for t in terms)
        if s:
            scores[slug] = float(s)
    models = MODEL_RE.findall(f"{title} {text}")
    if models:
        scores["llms"] = scores.get("llms", 0) + 1
        if any(t in hay for t in RELEASE_TERMS):
            scores["model-releases"] = scores.get("model-releases", 0) + 3
    by_type = {"paper": "research", "model_release": "model-releases", "tool_update": "developer-tools",
               "repository": "open-source"}
    if content_type in by_type:
        scores[by_type[content_type]] = scores.get(by_type[content_type], 0) + 4
    if section_hint:
        for part in re.split(r"[/,|>]", section_hint.lower()):
            slug = SECTION_HINTS.get(part.strip())
            if slug:
                scores[slug] = scores.get(slug, 0) + 3
    if not scores:
        return [CategoryAssignment(slug="llms", confidence=0.3)]
    top = sorted(scores.items(), key=lambda x: -x[1])[:3]
    best = top[0][1]
    return [
        CategoryAssignment(slug=slug, confidence=round(min(0.95, 0.4 + 0.5 * s / best), 2))
        for slug, s in top
        if s >= max(1.5, best * 0.4)
    ] or [CategoryAssignment(slug=top[0][0], confidence=0.5)]


def claim_type_of(title: str, text: str, publisher_kind: str | None, content_type: str | None) -> str:
    hay = f" {title} {text} ".lower()
    if any(t in hay for t in RUMOR_TERMS):
        return "rumor"
    if content_type == "paper" or publisher_kind == "research":
        return "research_finding"
    if publisher_kind == "official" or content_type in ("model_release", "tool_update"):
        return "official_announcement"
    if publisher_kind in ("researcher", "newsletter", "social", "podcast"):
        return "opinion"
    if sum(t in hay for t in MARKETING_TERMS) >= 2:
        return "marketing_claim"
    return "third_party_report"


_MONEY_RE = re.compile(r"\$\s?(\d+(?:\.\d+)?)\s?(billion|bn|b\b|million|m\b|trillion)", re.I)


def sentiment_of(text: str) -> str:
    ws = tokens(text)
    pos = sum(w in POSITIVE for w in ws)
    neg = sum(w in NEGATIVE for w in ws)
    if pos == neg == 0:
        return "neutral"
    if pos and neg and min(pos, neg) / max(pos, neg) >= 0.5:
        return "mixed"
    return "positive" if pos > neg else "negative"


def significance(title: str, text: str, categories: list[CategoryAssignment], entities: list[Entity],
                 content_type: str | None = None) -> tuple[int, str]:
    """Technical and industry significance (0-100) from textual signals. Not a measure of truth."""
    hay = f" {title} {text} ".lower()
    score, factors = 25, []
    ents = {e.name for e in entities}
    models = [e.name for e in entities if e.type == "model"]
    labs = sorted(ents & MAJOR_LABS)
    released = any(t in hay for t in RELEASE_TERMS)
    if models and released:
        score += 25
        factors.append(f"new model release ({models[0]})")
    elif released and labs:
        score += 12
        factors.append("product or feature launch")
    if labs:
        score += 10
        factors.append(f"involves {', '.join(labs[:2])}")
    money = _MONEY_RE.search(f"{title} {text}")
    if money and any(t in hay for t in ("raise", "funding", "valuation", "acqui", "invest", "deal")):
        big = money.group(2).lower() in ("billion", "bn", "b", "trillion")
        score += 18 if big else 8
        factors.append(f"funding/deal of ${money.group(1)} {money.group(2)}")
    if any(t in hay for t in ("state-of-the-art", "state of the art", "outperforms", "sota", "new record")) or any(
        e.type == "benchmark" for e in entities
    ):
        score += 8
        factors.append("benchmark or state-of-the-art claim")
    if any(t in hay for t in ("open-weight", "open weights", "open-source", "open source")) and models:
        score += 6
        factors.append("open-weight availability")
    if any(c.slug == "policy" for c in categories) and any(t in hay for t in ("passes", "signed", "law", "ruling", "fine")):
        score += 12
        factors.append("binding policy or legal action")
    if content_type == "paper":
        score += 5
        factors.append("research paper")
    if content_type in ("social_post", "discussion"):
        score -= 10
    score = max(5, min(90, score))
    reason = "Signals: " + (", ".join(factors) if factors else "routine update") + "."
    return score, reason


class HeuristicProvider(NewsAIProvider):
    name = "heuristic"

    async def analyze_article(self, article: ArticleInput) -> LLMResult[ArticleAnalysis]:
        text = article.text or ""
        sentences = split_sentences(text) or [article.title]
        cats = categorize(article.title, text, article.section_hint, article.content_type)
        ents = extract_entities(f"{article.title}. {text}")
        score, reason = significance(article.title, text, cats, ents, article.content_type)
        takeaways = [s for s in sentences[:4] if len(s.split()) >= 5] or [article.title]
        out = ArticleAnalysis(
            short_summary=take_words(sentences, 50),
            medium_summary=take_words(sentences, 120),
            detailed_summary=take_words(sentences, 200),
            key_takeaways=takeaways[:4],
            categories=cats,
            entities=ents,
            keywords=extract_keywords(article.title, text) or extract_keywords(article.title, article.title),
            sentiment=sentiment_of(f"{article.title} {text}"),
            claim_type=claim_type_of(article.title, text, article.publisher_kind, article.content_type),
            importance_score=score,
            importance_reason=reason,
        )
        return LLMResult(output=out, model=MODEL, prompt_version=VERSION)

    async def analyze_paper(self, paper: PaperInput) -> LLMResult[PaperAnalysis]:
        # Explaining methodology, findings and limitations requires understanding the abstract. Rather than
        # produce a misleading extract, signal that no analysis is available so callers show the abstract.
        raise LLMError("paper analysis requires a local language model (LLM_PROVIDER=ollama)")

    async def write_briefing_notes(self, items: list[SourceDoc]) -> LLMResult[BriefingNarrative]:
        return LLMResult(output=BriefingNarrative(what_matters=[], watch_next=[]), model=MODEL, prompt_version=VERSION)

    async def compare_coverage(self, docs: list[SourceDoc]) -> LLMResult[StoryComparison]:
        by_publisher: dict[str, list[SourceDoc]] = {}
        for d in docs:
            by_publisher.setdefault(d.publisher, []).append(d)
        entity_sources: dict[str, set[int]] = {}
        for d in docs:
            names = {e["name"] for e in (d.entities or [])} or {e.name for e in extract_entities(f"{d.title}. {d.text}")}
            for n in names:
                entity_sources.setdefault(n, set()).add(d.article_id)
        pub_of = {d.article_id: d.publisher for d in docs}
        shared = []
        for name, ids in sorted(entity_sources.items(), key=lambda x: -len(x[1])):
            if len({pub_of[i] for i in ids}) >= 2:
                shared.append(SharedFact(statement=f"Coverage from multiple publishers involves {name}.", article_ids=sorted(ids)))
        emphasis = [
            Emphasis(article_id=d.article_id, focus=", ".join(d.keywords[:4]) if d.keywords else d.title) for d in docs
        ]
        claims = []
        for d in docs:
            first = (split_sentences(d.text) or [d.title])[0]
            claims.append(SingleSourceClaim(statement=first, article_id=d.article_id, attribution=f"as reported by {d.publisher}"))
        lead = max(docs, key=lambda d: len(d.text or ""))
        out = StoryComparison(
            story_title=lead.title,
            event_summary=take_words(split_sentences(lead.text) or [lead.title], 80),
            shared_facts=shared[:6],
            single_source_claims=claims[:8],
            emphasis=emphasis,
            conflicting_claims=[],
            opinions=[],
            uncertainties=["Automated comparison without an LLM cannot detect conflicting claims or opinions; "
                           "read the original articles for nuance."],
            missing_information=[],
        )
        return LLMResult(output=out, model=MODEL, prompt_version=VERSION)

    async def answer_question(self, question: str, docs: list[SourceDoc]) -> LLMResult[AssistantAnswer]:
        if not docs:
            out = AssistantAnswer(
                insufficient_information=True,
                summary="I couldn't find items in the AI Pulse database that cover this question.",
                points=[],
                follow_up_questions=[],
            )
            return LLMResult(output=out, model=MODEL, prompt_version=VERSION)
        points = [
            AnswerPoint(text=f"{d.publisher}: {take_words(split_sentences(d.text) or [d.title], 45)}", sources=[i])
            for i, d in enumerate(docs[:6], start=1)
        ]
        refs = "".join(f"[{i}]" for i in range(1, min(len(docs), 3) + 1))
        out = AssistantAnswer(
            insufficient_information=False,
            summary=(
                f"These are the most relevant items in the AI Pulse database for your question {refs}. "
                "This answer was assembled extractively without an LLM, so it lists the sources rather than "
                "synthesizing them."
            ),
            points=points,
            follow_up_questions=[],
        )
        return LLMResult(output=out, model=MODEL, prompt_version=VERSION)
