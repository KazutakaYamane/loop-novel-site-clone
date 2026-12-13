<?php

declare(strict_types=1);

use App\Models\Episode;
use App\Models\User;
use App\Models\Work;
use Illuminate\Foundation\Http\Middleware\PreventRequestForgery;
use Illuminate\Support\Facades\DB;

beforeEach(function () {
    $this->owner = User::factory()->create();
    $this->work = Work::factory()->for($this->owner)->create();
    $this->episode = Episode::factory()->for($this->work)->published()->create(['published_at' => now()->subDay()]);
    $this->url = "/api/my/works/{$this->work->id}/episodes/{$this->episode->id}/publication";
    $this->input = ['title' => '改題', 'body' => '改稿'];
});

test('editing keeps publication time and status', function () {
    $original = $this->episode->fresh()->published_at;
    $this->actingAs($this->owner)->putJson($this->url, $this->input)->assertOk()->assertJson($this->input);
    $fresh = $this->episode->fresh();
    expect($fresh->only('title', 'body'))->toBe($this->input)
        ->and($fresh->isPublished())->toBeTrue()
        ->and($fresh->published_at->equalTo($original))->toBeTrue();
})->group('AC-F9174-2');

test('empty edits are refused', function (string $body) {
    $before = $this->episode->fresh()->toArray();
    $this->actingAs($this->owner)->putJson($this->url, ['title' => '改題', 'body' => $body])
        ->assertUnprocessable()->assertJsonValidationErrors(['body' => '本文が空のエピソードは公開できません。']);
    expect($this->episode->fresh()->toArray())->toBe($before);
})->with(['', "　 \n"])->group('AC-F9174-3');

test('publication changes require ownership and the right work', function (string $method) {
    $before = $this->episode->fresh()->toArray();
    $this->json($method, $this->url, $this->input)->assertUnauthorized();
    $this->actingAs(User::factory()->create())->json($method, $this->url, $this->input)->assertForbidden();
    $other = Work::factory()->for($this->owner)->create();
    $this->actingAs($this->owner)->json($method, "/api/my/works/{$other->id}/episodes/{$this->episode->id}/publication", $this->input)->assertNotFound();
    expect($this->episode->fresh()->toArray())->toBe($before);
})->with(['PUT', 'DELETE'])->group('AC-F9174-6');

test('publication changes require a valid token unless same-origin', function (string $method, array $headers) {
    $before = $this->episode->fresh()->toArray();
    $this->app->singleton(PreventRequestForgery::class, fn ($app) => new class($app, $app['encrypter']) extends PreventRequestForgery
    {
        protected function runningUnitTests()
        {
            return false;
        }
    });
    foreach ([[], ['Sec-Fetch-Site' => 'cross-site']] as $origin) {
        $this->actingAs($this->owner)->withSession(['_token' => 'valid'])
            ->json($method, $this->url, $this->input, $headers + $origin)->assertStatus(419);
        expect($this->episode->fresh()->toArray())->toBe($before);
    }

    $this->json($method, $this->url, $this->input, $headers + ['Sec-Fetch-Site' => 'same-origin'])->assertOk();
    $fresh = $this->episode->fresh();
    expect($fresh->isPublished())->toBe($method === 'PUT')
        ->and($fresh->only('title', 'body'))->toBe($method === 'PUT' ? $this->input : $this->episode->only('title', 'body'));
})->with(['PUT', 'DELETE'])->with(['missing' => [[]], 'forged' => [['X-CSRF-TOKEN' => 'forged']]])->group('AC-F9174-6');

test('both changes lock and reject a withdrawn episode', function (string $method) {
    $this->actingAs($this->owner)->deleteJson($this->url)->assertOk();
    $before = $this->episode->fresh()->toArray();
    DB::enableQueryLog();
    $this->json($method, $this->url, $this->input)->assertConflict()
        ->assertJson(['message' => 'このエピソードは下書きです。画面を読み込み直してください。']);
    expect(collect(DB::getQueryLog())->pluck('query')->implode(' '))->toMatch('/from `episodes` .*?for update/i')
        ->and($this->episode->fresh()->toArray())->toBe($before);
})->with(['PUT', 'DELETE'])->group('AC-F9174-6');

test('only republication moves a work ahead of newer releases and creation order stays fixed', function () {
    $other = Work::factory()->for($this->owner)->create();
    Episode::factory()->for($other)->published()->create(['published_at' => now()->subHour()]);
    $arrivals = fn () => $this->getJson('/api/new-arrivals')->assertOk()->json('data.*.id');
    $this->actingAs($this->owner)->putJson($this->url, $this->input)->assertOk();
    expect($arrivals())->toBe([$other->id, $this->work->id]);

    $this->deleteJson($this->url)->assertOk();
    expect($arrivals())->toBe([$other->id]);
    $later = Episode::factory()->for($this->work)->published()->create(['published_at' => now()->subHours(2)]);
    $this->postJson($this->url, $this->input)->assertOk();
    expect($arrivals())->toBe([$this->work->id, $other->id])
        ->and($this->getJson("/api/works/{$this->work->id}")->assertOk()->json('data.episodes.*.id'))->toBe([$this->episode->id, $later->id]);
})->group('AC-F9174-2', 'AC-F9174-5');
