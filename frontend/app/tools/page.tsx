import { ArticleList } from "@/components/news/article-list";
import { PageHeader } from "@/components/news/section";

export const metadata = { title: "Tools & releases" };

export default function ToolsPage() {
  return (
    <div>
      <PageHeader title="Developer tools & releases" description="Release notes and changelogs from AI SDKs, inference engines, agent frameworks and coding assistants." />
      <ArticleList path="/articles?content_type=tool_update" />
    </div>
  );
}
