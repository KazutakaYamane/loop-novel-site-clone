import type { Metadata } from "next";
import { cachedPublicEpisode } from "@/lib/cache/publicEpisode";

export async function generateMetadata({ params }: LayoutProps<"/works/[workId]/episodes/[episodeId]">): Promise<Metadata> {
  const { workId, episodeId } = await params;
  const episode = await cachedPublicEpisode(workId, episodeId);
  if (episode === null) {
    return {};
  }
  const title = `${episode.title} - ${episode.work.title}`;
  return {
    title,
    openGraph: { title, description: episode.work.introduction || title },
  };
}

export default function EpisodeLayout({ children }: LayoutProps<"/works/[workId]/episodes/[episodeId]">) {
  return children;
}
