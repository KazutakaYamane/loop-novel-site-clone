import { afterEach, expect, test, vi } from "vitest";
import { logOut } from "@/lib/auth/logout";
import { startDemo } from "@/lib/auth/startDemo";
import { fetchCsrfToken } from "./csrfToken";
import { saveEpisode } from "./episodeMutations";
import { DEMO_SESSION_EXPIRED_EVENT, DEMO_SESSION_STALE_EVENT, isDemoSessionExpired } from "./sessionExpired";
import { createWork } from "./workMutations";

const expiryHeaders = { "X-Demo-Session-Expired": "1" };

afterEach(() => vi.unstubAllGlobals());

test("recognizes only the API's expired session flag", () => {
  expect(isDemoSessionExpired(new Response(null, { headers: expiryHeaders }))).toBe(true);
  expect(isDemoSessionExpired(new Response(null, { status: 401 }))).toBe(false);
  expect(isDemoSessionExpired(new Response(null, { headers: { "X-Demo-Session-Expired": "0" } }))).toBe(false);
});

test("a stale CSRF lookup redirects an open form but lets a user start a fresh demo", async () => {
  const dispatchEvent = vi.fn();
  vi.stubGlobal("window", { dispatchEvent });
  const fetchApi = vi.fn<typeof fetch>().mockImplementation(async (input) =>
    input === "/api/csrf-token"
      ? Response.json({ token: "guest-token" }, { headers: expiryHeaders })
      : new Response(null, { status: 201 }),
  );
  vi.stubGlobal("fetch", fetchApi);

  await expect(fetchCsrfToken()).resolves.toBeNull();
  expect(fetchApi).toHaveBeenCalledWith("/api/csrf-token", expect.objectContaining({ cache: "no-store" }));
  expect(dispatchEvent).toHaveBeenCalledOnce();
  expect(dispatchEvent.mock.calls[0][0]).toHaveProperty("type", DEMO_SESSION_EXPIRED_EVENT);

  dispatchEvent.mockClear();
  await expect(startDemo("reader")).resolves.toBe(true);
  expect(fetchApi).toHaveBeenLastCalledWith("/api/demo-sessions", expect.objectContaining({
    headers: expect.objectContaining({ "X-CSRF-TOKEN": "guest-token" }),
  }));
  expect(dispatchEvent).not.toHaveBeenCalled();
});

test.each([
  ["episode save", () => saveEpisode(1, 2, { title: "話", body: "本文" })],
  ["work creation", () => createWork({ title: "作品", introduction: "" })],
  ["logout", () => logOut()],
  ["demo login", () => startDemo("reader")],
] satisfies [string, () => Promise<unknown>][])("@AC-F9-4 a session expiring during %s still redirects to login", async (_label, submit) => {
  const dispatchEvent = vi.fn();
  vi.stubGlobal("window", { dispatchEvent });
  const fetchApi = vi.fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ token: "old-token" }))
    .mockResolvedValueOnce(new Response(null, { status: 419, headers: expiryHeaders }));
  vi.stubGlobal("fetch", fetchApi);

  const result = await submit();

  expect(fetchApi).toHaveBeenCalledTimes(2);
  expect(dispatchEvent).toHaveBeenCalledOnce();
  expect(dispatchEvent.mock.calls[0][0]).toHaveProperty("type", DEMO_SESSION_EXPIRED_EVENT);
  if (typeof result !== "boolean") {
    expect(result).toMatchObject({ ok: false, errors: { form: [expect.any(String)] } });
  } else {
    expect(result).toBe(false);
  }
});

test.each([
  [429, "rate-limited", [DEMO_SESSION_STALE_EVENT]],
  [500, false, [DEMO_SESSION_STALE_EVENT]],
  [201, true, []],
] as const)("@AC-F9-4 a demo login answered %i from an expired session reports the stale layout only when it fails", async (status, expected, events) => {
  const dispatchEvent = vi.fn();
  vi.stubGlobal("window", { dispatchEvent });
  vi.stubGlobal("fetch", vi.fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ token: "guest-token" }, { headers: expiryHeaders }))
    .mockResolvedValueOnce(new Response(null, { status })));

  await expect(startDemo("reader")).resolves.toBe(expected);
  expect(dispatchEvent.mock.calls.map(([event]) => event.type)).toEqual(events);
});

test("a failed demo login from a live or guest session does not refresh the layout", async () => {
  const dispatchEvent = vi.fn();
  vi.stubGlobal("window", { dispatchEvent });
  vi.stubGlobal("fetch", vi.fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ token: "guest-token" }))
    .mockResolvedValueOnce(new Response(null, { status: 429 })));

  await expect(startDemo("reader")).resolves.toBe("rate-limited");
  expect(dispatchEvent).not.toHaveBeenCalled();
});
