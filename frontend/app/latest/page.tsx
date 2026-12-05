import { ArticleList } from "@/components/news/article-list";
import { PageHeader } from "@/components/news/section";

export const metadata = { title: "Latest news" };

export default function LatestPage() {
  return (
    <>
      <PageHeader title="Latest" description="Every article as it arrives, newest first." />
      <ArticleList path="/articles/latest" />
    </>
  );
}
