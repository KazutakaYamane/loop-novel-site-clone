<?php

declare(strict_types=1);

use App\Models\Episode;
use App\Models\User;
use App\Models\Work;
use Illuminate\Support\Facades\Http;

test('changing a publication invalidates reader pages', function (string $method) {
    config(['services.next.revalidate_url' => 'http://web:3000', 'services.next.revalidate_secret' => 'test-secret']);
    Http::fake(['http://web:3000/*' => Http::response(null, 204)]);
    $owner = User::factory()->create();
    $work = Work::factory()->for($owner)->create();
    $episode = Episode::factory()->for($work)->published()->create();
    $this->actingAs($owner)->json($method, "/api/my/works/{$work->id}/episodes/{$episode->id}/publication", ['title' => '改題', 'body' => '改稿'])->assertOk();
    Http::assertSentCount(1);
})->with(['PUT', 'DELETE'])->group('AC-F9174-2', 'AC-F9174-4');
