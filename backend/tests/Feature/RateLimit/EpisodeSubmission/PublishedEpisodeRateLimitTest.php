<?php

declare(strict_types=1);

use App\Models\Episode;
use App\Models\User;
use App\Models\Work;

test('edits share the submission quota and withdrawal stays available', function () {
    $owner = User::factory()->create();
    $work = Work::factory()->for($owner)->create();
    $episode = Episode::factory()->for($work)->published()->create();
    $url = "/api/my/works/{$work->id}/episodes/{$episode->id}/publication";
    $this->actingAs($owner)->deleteJson($url)->assertOk();
    $this->postJson($url, ['title' => '公開', 'body' => '本文'])->assertOk();
    for ($i = 2; $i <= 30; $i++) {
        $this->putJson($url, ['title' => "更新{$i}", 'body' => '本文'])->assertOk();
    }
    $this->putJson($url, ['title' => '超過', 'body' => '本文'])->assertStatus(429);
    expect($episode->fresh()->title)->toBe('更新30');
    $this->deleteJson($url)->assertOk();
})->group('AC-F9174-3');
