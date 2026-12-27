<?php

use App\Models\Client;
use GuzzleHttp\Client as Guzzle;

// ruleid: call-without-timeout
$client = new Guzzle(['base_uri' => 'https://example.test']);
// ok: call-without-timeout
$client = new Guzzle(['base_uri' => 'https://example.test', 'timeout' => 5]);
// ok: call-without-timeout
$person = new Client(['name' => 'Ana']);
