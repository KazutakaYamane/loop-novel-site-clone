import { cacheLife, cacheTag } from "next/cache";
import { fetchPublicEpisode, type PublicEpisode } from "@/lib/api/publicWorks";
import { PUBLIC_PAGES_TAG } from "./publicPages";

// 話ページの公開 API の応答を Next.js のサーバーに残し、表示のたびに Laravel を呼ばない(docs/adr/0035)。
// まだ公開されていない話の null も残すので、公開のときに Laravel が必ずタグごと捨てさせる。
// 捨てる依頼が届かなかったときの古い表示は、expire の 5 分で終わる
export async function cachedPublicEpisode(workId: string, episodeId: string): Promise<PublicEpisode | null> {
  "use cache";
  cacheTag(PUBLIC_PAGES_TAG);
  cacheLife({ revalidate: 60, expire: 300 });
  return fetchPublicEpisode(workId, episodeId);
}
