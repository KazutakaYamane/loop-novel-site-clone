<?php

declare(strict_types=1);

namespace App\Actions\Episodes;

use App\Caching\PublicPageCache;
use App\Enums\EpisodeStatus;
use App\Exceptions\EpisodeNotPublished;
use App\Models\Episode;
use Illuminate\Support\Facades\DB;

final class UnpublishEpisode
{
    public function __construct(private readonly PublicPageCache $publicPages) {}

    public function handle(Episode $episode): Episode
    {
        return DB::transaction(function () use ($episode) {
            $locked = Episode::query()->whereKey($episode->id)->lockForUpdate()->sole();
            if (! $locked->isPublished()) {
                throw new EpisodeNotPublished;
            }
            $locked->status = EpisodeStatus::Draft;
            $locked->published_at = null;
            $locked->save();
            $this->publicPages->invalidate();

            return $locked;
        });
    }
}
