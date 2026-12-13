<?php

declare(strict_types=1);

namespace App\Actions\Episodes;

use App\Caching\PublicPageCache;
use App\Exceptions\EpisodeNotPublished;
use App\Models\Episode;
use Illuminate\Support\Facades\DB;

final class UpdatePublishedEpisode
{
    public function __construct(private readonly PublicPageCache $publicPages) {}

    public function handle(Episode $episode, string $title, string $body): Episode
    {
        return DB::transaction(function () use ($episode, $title, $body) {
            $locked = Episode::query()->whereKey($episode->id)->lockForUpdate()->sole();
            if (! $locked->isPublished()) {
                throw new EpisodeNotPublished;
            }
            $locked->fill(['title' => $title, 'body' => $body]);
            $locked->save();
            $this->publicPages->invalidate();

            return $locked;
        });
    }
}
