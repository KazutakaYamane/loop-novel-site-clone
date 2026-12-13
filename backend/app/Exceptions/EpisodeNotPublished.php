<?php

declare(strict_types=1);

namespace App\Exceptions;

use Symfony\Component\HttpKernel\Exception\HttpException;

final class EpisodeNotPublished extends HttpException
{
    public function __construct()
    {
        parent::__construct(409, 'このエピソードは下書きです。画面を読み込み直してください。');
    }
}
