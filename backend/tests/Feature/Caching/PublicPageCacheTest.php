<?php

declare(strict_types=1);

use App\Caching\PublicPageCache;
use App\Models\Episode;
use App\Models\User;
use App\Models\Work;
use Carbon\CarbonInterval as Duration;
use Illuminate\Http\Client\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Facades\Log;
use Illuminate\Support\Sleep;

beforeEach(function () {
    config([
        'services.next.revalidate_url' => 'http://web:3000',
        'services.next.revalidate_secret' => 'test-secret',
    ]);
});

function revalidationRequests(): int
{
    return Http::recorded(fn (Request $request) => $request->url() === 'http://web:3000/internal/revalidate')->count();
}

test('the request asks Next.js to drop its public page cache with the shared secret', function () {
    Http::fake(['http://web:3000/*' => Http::response(null, 204)]);

    app(PublicPageCache::class)->invalidate();

    Http::assertSent(fn (Request $request) => $request->method() === 'POST'
        && $request->url() === 'http://web:3000/internal/revalidate'
        && $request->header('X-Revalidate-Secret') === ['test-secret']);
    expect(revalidationRequests())->toBe(1);
});

test('the cache is dropped only after the transaction commits', function () {
    Http::fake(['http://web:3000/*' => Http::response(null, 204)]);

    DB::transaction(function () {
        app(PublicPageCache::class)->invalidate();
        expect(revalidationRequests())->toBe(0);
    });

    expect(revalidationRequests())->toBe(1);
});

test('a rolled back transaction does not drop the cache', function () {
    Http::fake(['http://web:3000/*' => Http::response(null, 204)]);

    try {
        DB::transaction(function () {
            app(PublicPageCache::class)->invalidate();
            throw new RuntimeException('rollback');
        });
    } catch (RuntimeException) {
    }

    expect(revalidationRequests())->toBe(0);
});

test('a request that keeps failing is sent three times and then reported without failing the caller', function () {
    Http::fake(['http://web:3000/*' => Http::sequence()
        ->push(null, 500)->push(null, 500)->push(null, 500)]);
    Log::spy();

    app(PublicPageCache::class)->invalidate();

    expect(revalidationRequests())->toBe(3);
    Log::shouldHaveReceived('error')->once();
});

test('a slow Next.js does not hold the caller for long', function () {
    Sleep::fake();
    // 実際には待たない。次の試行の前に空ける時間だけを記録する
    $pauses = [];
    Sleep::whenFakingSleep(function (Duration $duration) use (&$pauses) {
        $pauses[] = $duration->totalMilliseconds;
    });
    $options = [];
    Http::fake(['http://web:3000/*' => function (Request $request, array $sent) use (&$options) {
        $options[] = $sent;

        return count($options) === 1 ? Http::response(null, 500) : Http::response(null, 204);
    }]);

    app(PublicPageCache::class)->invalidate();

    expect($options)->toHaveCount(2)
        ->and($options[0]['timeout'])->toBe(2)
        ->and($pauses)->toBe([100.0]);
});

test('a request that succeeds on the second attempt is not reported', function () {
    Http::fake(['http://web:3000/*' => Http::sequence()->push(null, 500)->push(null, 204)]);
    Log::spy();

    app(PublicPageCache::class)->invalidate();

    expect(revalidationRequests())->toBe(2);
    Log::shouldNotHaveReceived('error');
});

test('nothing is sent when no Next.js address is configured', function (?string $url) {
    config(['services.next.revalidate_url' => $url]);
    Http::fake();

    app(PublicPageCache::class)->invalidate();

    Http::assertNothingSent();
})->with([[null], ['']]);

test('a trailing slash in the configured address is not doubled', function () {
    config(['services.next.revalidate_url' => 'http://web:3000/']);
    Http::fake(['http://web:3000/*' => Http::response(null, 204)]);

    app(PublicPageCache::class)->invalidate();

    expect(revalidationRequests())->toBe(1);
});

test('publishing an episode drops the public page cache', function () {
    Http::fake(['http://web:3000/*' => Http::response(null, 204)]);
    $owner = User::factory()->create();
    $work = Work::factory()->for($owner)->create();
    $episode = Episode::factory()->for($work)->create();

    $this->actingAs($owner)
        ->postJson("/api/my/works/{$work->id}/episodes/{$episode->id}/publication", ['title' => '公開', 'body' => '本文'])
        ->assertOk();

    expect(revalidationRequests())->toBe(1);
});

test('a publication that is refused does not drop the cache', function () {
    Http::fake(['http://web:3000/*' => Http::response(null, 204)]);
    $owner = User::factory()->create();
    $work = Work::factory()->for($owner)->create();
    $episode = Episode::factory()->for($work)->published()->create();

    $this->actingAs($owner)
        ->postJson("/api/my/works/{$work->id}/episodes/{$episode->id}/publication", ['title' => '公開', 'body' => '本文'])
        ->assertConflict();

    expect(revalidationRequests())->toBe(0);
});

test('updating a work drops the public page cache', function () {
    Http::fake(['http://web:3000/*' => Http::response(null, 204)]);
    $owner = User::factory()->create();
    $work = Work::factory()->for($owner)->create();

    $this->actingAs($owner)->putJson("/api/my/works/{$work->id}", [
        'title' => '新しいタイトル',
        'catchphrase' => '',
        'introduction' => '新しい紹介文',
        'genre' => 'mystery',
        'tags' => [],
        'rating_cruel' => false,
        'rating_violent' => false,
        'rating_sexual' => false,
        'serial_status' => 'running',
    ])->assertOk();

    expect(revalidationRequests())->toBe(1);
});

test('the demo reset drops the public page cache after restoring the seed', function () {
    Http::fake(['http://web:3000/*' => function () {
        // リセットの内容が DB に確定してから破棄を頼む。頼んだ時点で、シードに無い作品は残っていない
        expect(Work::query()->where('title', 'リセットで消える作品')->exists())->toBeFalse();

        return Http::response(null, 204);
    }]);
    $this->seed();
    Work::factory()->for(User::factory())->create(['title' => 'リセットで消える作品']);

    $this->artisan('app:reset')->assertSuccessful();

    expect(revalidationRequests())->toBe(1);
});
