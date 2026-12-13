<?php

declare(strict_types=1);

use App\Models\Episode;
use App\Models\User;
use App\Models\Work;

test('withdrawal ignores input and republication resets the clock', function () {
    $owner = User::factory()->create();
    $work = Work::factory()->for($owner)->create();
    $episode = Episode::factory()->for($work)->published()->create(['published_at' => now()->subDay()]);
    $url = "/api/my/works/{$work->id}/episodes/{$episode->id}/publication";
    $this->actingAs($owner)->deleteJson($url, ['title' => '未保存', 'body' => '未保存'])->assertOk()
        ->assertJson(['status' => 'draft', 'published_at' => null, 'title' => $episode->title, 'body' => $episode->body]);
    expect($episode->fresh()->published_at)->toBeNull();
    $this->freezeSecond();
    $this->postJson($url, ['title' => '再公開', 'body' => '本文'])->assertOk();
    expect($episode->fresh()->published_at->equalTo(now()))->toBeTrue();
})->group('AC-F9174-4', 'AC-F9174-5');
