import { ArticleList } from "@/components/news/article-list";
import { PageHeader } from "@/components/news/section";

export const metadata = { title: "Videos & podcasts" };

export default function VideosPage() {
  return (
    <div>
      <PageHeader title="Videos & podcasts" description="New uploads from AI labs, researchers and educators on YouTube, plus AI podcasts." />
      <ArticleList path="/articles?content_type=video&content_type=podcast" />
    </div>
  );
}
