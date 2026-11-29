import { afterEach, expect, test, vi } from "vitest";
import { cacheLife, cacheTag } from "next/cache";
import { fetchPublicEpisode, type PublicEpisode } from "@/lib/api/publicWorks";
import { cachedPublicEpisode } from "./publicEpisode";
import { PUBLIC_PAGES_TAG } from "./publicPages";

vi.mock("next/cache", () => ({ cacheLife: vi.fn(), cacheTag: vi.fn() }));
vi.mock("@/lib/api/publicWorks", () => ({ fetchPublicEpisode: vi.fn() }));

afterEach(() => {
  vi.clearAllMocks();
});

const episode: PublicEpisode = {
  id: 2,
  title: "第2話",
  body: "本文",
  work: { id: 1, title: "作品", introduction: "紹介" },
  previous_id: 1,
  next_id: null,
};

test("returns the episode that the public API returns, tagged so that Laravel can drop it", async () => {
  vi.mocked(fetchPublicEpisode).mockResolvedValue(episode);

  await expect(cachedPublicEpisode("1", "2")).resolves.toEqual(episode);

  expect(fetchPublicEpisode).toHaveBeenCalledWith("1", "2");
  expect(cacheTag).toHaveBeenCalledWith(PUBLIC_PAGES_TAG);
  expect(PUBLIC_PAGES_TAG).toBe("public-pages");
});

test("keeps a missing episode as well, so that its publication must drop it", async () => {
  vi.mocked(fetchPublicEpisode).mockResolvedValue(null);

  await expect(cachedPublicEpisode("1", "9")).resolves.toBeNull();

  expect(cacheTag).toHaveBeenCalledWith(PUBLIC_PAGES_TAG);
});

test("expires an entry that Laravel failed to drop within five minutes", async () => {
  vi.mocked(fetchPublicEpisode).mockResolvedValue(episode);

  await cachedPublicEpisode("1", "2");

  expect(cacheLife).toHaveBeenCalledWith({ revalidate: 60, expire: 300 });
});
