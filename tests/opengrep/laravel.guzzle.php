<?php

use GuzzleHttp\Client;

// ruleid: call-without-timeout
$client = new Client(['base_uri' => 'https://example.test']);
// ok: call-without-timeout
$client = new Client(['base_uri' => 'https://example.test', 'timeout' => 5]);
