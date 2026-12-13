<?php

declare(strict_types=1);

namespace App\Exceptions;

use Symfony\Component\HttpKernel\Exception\HttpException;

final class EpisodeAlreadyPublished extends HttpException
{
    public function __construct()
    {
        parent::__construct(409, 'このエピソードは公開済みです。画面を読み込み直してください。');
    }
}
