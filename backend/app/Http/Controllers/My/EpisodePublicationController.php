<?php

declare(strict_types=1);

namespace App\Http\Controllers\My;

use App\Actions\Episodes\PublishEpisode;
use App\Actions\Episodes\UnpublishEpisode;
use App\Actions\Episodes\UpdatePublishedEpisode;
use App\Http\Controllers\Controller;
use App\Http\Requests\My\PublishEpisodeRequest;
use App\Http\Resources\EpisodeResource;
use App\Models\Episode;
use App\Models\Work;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Gate;

final class EpisodePublicationController extends Controller
{
    public function store(PublishEpisodeRequest $request, Work $work, Episode $episode, PublishEpisode $publish): JsonResponse
    {
        Gate::authorize('update', $work);

        $published = $publish->handle($episode, $request->title(), $request->body());

        return new JsonResponse((new EpisodeResource($published))->resolve($request));
    }

    public function update(PublishEpisodeRequest $request, Work $work, Episode $episode, UpdatePublishedEpisode $update): JsonResponse
    {
        Gate::authorize('update', $work);

        $updated = $update->handle($episode, $request->title(), $request->body());

        return new JsonResponse((new EpisodeResource($updated))->resolve($request));
    }

    public function destroy(Request $request, Work $work, Episode $episode, UnpublishEpisode $unpublish): JsonResponse
    {
        Gate::authorize('update', $work);

        $draft = $unpublish->handle($episode);

        return new JsonResponse((new EpisodeResource($draft))->resolve($request));
    }
}
