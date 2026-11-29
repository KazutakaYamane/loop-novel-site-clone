import { createHash, timingSafeEqual } from "node:crypto";
import { revalidateTag } from "next/cache";
import { PUBLIC_PAGES_TAG } from "@/lib/cache/publicPages";

function digest(value: string): Buffer {
  return createHash("sha256").update(value).digest();
}

// Laravel(App\Caching\PublicPageCache)だけが呼ぶ。誰でも開ける Next.js のオリジンにあるので、
// compose が app と web に渡す共有の値で呼び出し元を確かめる。長さの違う値も同じ時間で比べるため、ハッシュを比べる
function fromLaravel(request: Request): boolean {
  const secret = process.env.REVALIDATE_SECRET;
  const sent = request.headers.get("x-revalidate-secret");
  if (!secret || sent === null) {
    return false;
  }
  return timingSafeEqual(digest(sent), digest(secret));
}

export async function POST(request: Request): Promise<Response> {
  if (!fromLaravel(request)) {
    return new Response(null, { status: 401 });
  }
  // 古い内容を返しながら作り直す既定の動きにすると、公開の直後に古い話ページが出る(AC-F4-4)。すぐに捨てる
  revalidateTag(PUBLIC_PAGES_TAG, { expire: 0 });
  return new Response(null, { status: 204 });
}
