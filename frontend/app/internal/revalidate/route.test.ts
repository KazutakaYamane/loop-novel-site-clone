import { afterEach, expect, test, vi } from "vitest";
import { revalidateTag } from "next/cache";
import { PUBLIC_PAGES_TAG } from "@/lib/cache/publicPages";
import { POST } from "./route";

vi.mock("next/cache", () => ({ revalidateTag: vi.fn() }));

afterEach(() => {
  vi.unstubAllEnvs();
  vi.clearAllMocks();
});

function request(secret?: string): Request {
  const headers = secret === undefined ? undefined : { "X-Revalidate-Secret": secret };
  return new Request("http://web:3000/internal/revalidate", { method: "POST", headers });
}

test("drops the public pages at once when Laravel sends the shared secret", async () => {
  vi.stubEnv("REVALIDATE_SECRET", "local-secret");

  const response = await POST(request("local-secret"));

  expect(response.status).toBe(204);
  expect(revalidateTag).toHaveBeenCalledExactlyOnceWith(PUBLIC_PAGES_TAG, { expire: 0 });
});

test.each([
  ["a wrong secret", "other-secret"],
  ["a secret that only starts the same", "local-secret-and-more"],
  ["no secret", undefined],
])("refuses a request with %s", async (_, secret) => {
  vi.stubEnv("REVALIDATE_SECRET", "local-secret");

  const response = await POST(request(secret));

  expect(response.status).toBe(401);
  expect(revalidateTag).not.toHaveBeenCalled();
});

test.each([
  ["empty", ""],
  ["missing", undefined],
])("refuses every request when the configured secret is %s", async (_, configured) => {
  vi.stubEnv("REVALIDATE_SECRET", configured);

  const response = await POST(request(""));

  expect(response.status).toBe(401);
  expect(revalidateTag).not.toHaveBeenCalled();
});
