export interface Page<T> {
  items: T[];
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface SourceBrief {
  id: number;
  name: string;
  website_url: string | null;
  country: string | null;
  kind?: string;
  organization?: string | null;
  person?: string | null;
}

export interface CategoryBrief {
  slug: string;
  name: string;
  confidence?: number | null;
}

export interface Category {
  id: number;
  name: string;
  slug: string;
  description: string | null;
}

export type Sentiment = "positive" | "negative" | "neutral" | "mixed";

export interface ArticleCard {
  id: number;
  title: string;
  source: SourceBrief;
  original_url: string;
  image_url: string | null;
  author: string | null;
  published_at: string;
  published_at_estimated: boolean;
  description: string | null;
  short_summary: string | null;
  ai_generated_summary: boolean;
  categories: CategoryBrief[];
  importance_score: number | null;
  sentiment: Sentiment | null;
  reading_time_minutes: number;
  story_id: number | null;
  is_bookmarked: boolean;
  reasons?: string[] | null;
  content_type: ContentType;
  claim_type: ClaimType | null;
  is_primary_source: boolean;
  engagement: number | null;
  media: {
    video_id?: string; audio_url?: string; discussion_url?: string; hf_url?: string; pdf_url?: string;
    code_url?: string; authors?: string[]; arxiv_id?: string;
  };
}

export type ContentType =
  | "announcement" | "news" | "paper" | "model_release" | "tool_update" | "repository" | "video"
  | "social_post" | "podcast" | "discussion" | "newsletter" | "analysis";

export type ClaimType =
  | "official_announcement" | "third_party_report" | "research_finding" | "marketing_claim" | "opinion" | "rumor";

export interface BriefingSource { name: string; url: string }

export interface BriefingItem {
  article_id: number;
  title: string;
  summary: string | null;
  why: string | null;
  importance: number | null;
  content_type: ContentType;
  claim_type: ClaimType | null;
  published_at: string;
  story_id: number | null;
  source: string;
  url: string;
  sources: BriefingSource[];
}

export interface BriefingNote { text: string; article_ids: number[]; refs: { n: number; title: string; url: string }[] }

export interface Briefing {
  id: number;
  date: string;
  edition: "morning" | "evening";
  generated_at: string;
  ai_model: string | null;
  window_start: string;
  window_end: string;
  sections: { key: string; title: string; items: BriefingItem[] }[];
  what_matters: BriefingNote[];
  watch_next: BriefingNote[];
  notes_generated_by: string | null;
}

export interface Paper {
  id: number;
  article_id: number;
  arxiv_id: string | null;
  title: string;
  authors: string[];
  abstract: string;
  paper_url: string;
  pdf_url: string | null;
  code_url: string | null;
  published_at: string;
  upvotes: number;
  analysis: null | {
    research_problem: string; methodology: string; main_findings: string; limitations: string;
    practical_applications: string; beginner_explanation: string;
  };
  analysis_model: string | null;
  ai_generated: boolean;
}

export interface AIModel {
  id: number;
  slug: string;
  name: string;
  developer: string;
  family: string | null;
  model_type: string;
  open_weight: boolean | null;
  license: string | null;
  parameter_count: number | null;
  context_window: number | null;
  input_modalities: string[];
  output_modalities: string[];
  api_available: boolean;
  pricing: { prompt?: number | string; completion?: number | string } & Record<string, unknown>;
  docs_url: string | null;
  hf_id: string | null;
  openrouter_id: string | null;
  downloads: number | null;
  likes: number | null;
  released_at: string;
  releases?: { released_at: string; spec_source: string; source_name: string; source_url: string; benchmarks: unknown[] }[];
}

export interface Repo {
  id: number;
  platform: "github" | "huggingface";
  kind: string;
  full_name: string;
  description: string | null;
  url: string;
  language: string | null;
  license: string | null;
  topics: string[];
  stars: number;
  forks: number;
  downloads: number | null;
  repo_created_at: string | null;
}

export interface TrendEntity {
  entity_id: number; name: string; slug: string; type: string; mentions: number; previous_mentions: number;
  sources: number; papers: number; official_posts: number; growth: number; score: number; series: number[];
}

export interface Trends {
  window: "day" | "week" | "month";
  start: string;
  end: string;
  days: string[];
  entities: TrendEntity[];
  topics: { slug: string; name: string; count: number; previous: number; growth: number }[];
  volume_by_type: Record<string, number>;
  note: string;
}

export interface Notification {
  id: number;
  kind: string;
  title: string;
  body: string | null;
  article_id: number | null;
  story_id: number | null;
  importance: number;
  read_at: string | null;
  created_at: string;
}

export interface Entity {
  name: string;
  type: string;
}

export interface StoryBrief {
  id: number;
  title: string;
  article_count: number;
  source_count: number;
}

export interface ArticleDetail extends ArticleCard {
  medium_summary: string | null;
  detailed_summary: string | null;
  key_takeaways: string[];
  entities: Entity[];
  keywords: string[];
  importance_reason: string | null;
  ai_model: string | null;
  ai_is_fallback: boolean;
  processed_at: string | null;
  processing_status: string;
  story: StoryBrief | null;
}

export interface Story {
  id: number;
  title: string;
  summary: string | null;
  importance_score: number;
  first_published_at: string;
  last_updated_at: string;
  article_count: number;
  source_count: number;
  articles: ArticleCard[];
}

export interface TimelineEntry {
  published_at: string;
  article_id: number;
  title: string;
  publisher: string;
  summary: string | null;
  url: string;
}

export interface Comparison {
  story_title: string;
  event_summary: string;
  shared_facts: { statement: string; article_ids: number[] }[];
  single_source_claims: { statement: string; article_id: number; attribution: string }[];
  emphasis: { article_id: number; focus: string }[];
  conflicting_claims: { topic: string; positions: { article_id: number; claim: string }[] }[];
  opinions: { statement: string; article_id: number }[];
  uncertainties: string[];
  missing_information: string[];
  article_ids: number[];
  ai_model: string;
  is_fallback: boolean;
  generated_at: string;
}

export interface StoryDetail extends Story {
  timeline: TimelineEntry[];
  comparison: Comparison | null;
}

export interface User {
  id: number;
  name: string;
  email: string;
  role: "user" | "admin";
  profile_image: string | null;
  email_verified: boolean;
  created_at: string;
}

export interface Preferences {
  preferred_categories: string[];
  preferred_languages: string[];
  preferred_regions: string[];
  notification_settings: Record<string, unknown>;
  personalization_enabled: boolean;
}

export interface Followed {
  id: number;
  entity_type: string;
  entity_name: string;
  created_at: string;
}

export interface Collection {
  id: number;
  name: string;
  created_at: string;
  article_count: number;
}

export interface AskResponse {
  question: string;
  answer: {
    insufficient_information: boolean;
    summary: string;
    points: { text: string; sources: number[] }[];
    follow_up_questions: string[];
  };
  sources: { n: number; article_id: number; title: string; publisher: string; url: string; published_at: string }[];
  ai_model: string;
  is_fallback: boolean;
}

