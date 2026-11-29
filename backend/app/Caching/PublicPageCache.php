<?php

declare(strict_types=1);

namespace App\Caching;

use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Facades\Log;
use Throwable;

// Next.js がキャッシュした公開ページ(話ページ)を捨てさせる(docs/adr/0035)。
// 確定前に頼むと、確定前の内容を読んだ描画がキャッシュに残るので、トランザクションの確定後に送る。
// 届かなくても呼び出し元の操作(公開や保存)は確定済みなので失敗にせず、ログに残す。
// その間の古い表示は、Next.js 側のキャッシュの寿命で終わる
final class PublicPageCache
{
    public function invalidate(): void
    {
        DB::afterCommit(fn () => $this->send());
    }

    private function send(): void
    {
        $baseUrl = config('services.next.revalidate_url');
        if (! is_string($baseUrl) || $baseUrl === '') {
            return;
        }

        try {
            Http::timeout(2)
                ->retry(3, 100)
                ->withHeaders(['X-Revalidate-Secret' => config()->string('services.next.revalidate_secret', '')])
                ->post(rtrim($baseUrl, '/').'/internal/revalidate');
        } catch (Throwable $exception) {
            Log::error('Could not drop the Next.js public page cache.', ['exception' => $exception]);
        }
    }
}
