<?php

class ReportService
{
    public function totals($request, $query, $id)
    {
        // ruleid: env-outside-config
        $key = env('REPORT_KEY');
        // ok: env-outside-config
        $key = config('services.report.key');
        // ruleid: raw-sql-interpolation
        $rows = DB::select("SELECT * FROM reports WHERE id = $id");
        // ok: raw-sql-interpolation
        $rows = DB::select('SELECT * FROM reports WHERE id = ?', [$id]);
        // ruleid: raw-sql-interpolation
        $query->whereRaw("name like '%{$request->name}%'");
        // ok: raw-sql-interpolation
        $query->whereRaw('name like ?', ["%{$request->name}%"]);
        // ruleid: raw-sql-interpolation
        $rows = DB::select('SELECT * FROM reports WHERE id = ' . $id);
        // ruleid: raw-sql-interpolation
        $rows = DB::connection('reporting')->selectOne("SELECT * FROM reports WHERE id = $id");
        // ruleid: raw-sql-interpolation
        $rows = Report::orderByRaw($request->sort . ' desc')->get();
        // ok: raw-sql-interpolation
        $rows = $query->select('name')->orderByRaw('created_at desc')->get();
        $ch = curl_init();
        // ruleid: tls-verification-off
        curl_setopt($ch, CURLOPT_SSL_VERIFYPEER, false);
        // ruleid: tls-verification-off
        Http::withoutVerifying()->get('https://example.test');
        // ruleid: tls-verification-off
        $client = new Client(['base_uri' => 'https://example.test', 'verify' => false]);
        // ruleid: tls-verification-off
        $client->request('GET', '/reports', ['verify' => false]);
        // ok: tls-verification-off
        Http::get('https://example.test');
        // ok: tls-verification-off
        $flags = ['verify' => false, 'notify' => true];
        // ruleid: call-without-timeout
        $client = new \GuzzleHttp\Client(['base_uri' => 'https://example.test']);
        // ok: call-without-timeout
        $client = new \GuzzleHttp\Client(['base_uri' => 'https://example.test', 'timeout' => 5]);
        // ruleid: call-without-timeout
        $body = curl_exec($ch);
        curl_setopt($ch, CURLOPT_TIMEOUT, 5);
        // ok: call-without-timeout
        $body = curl_exec($ch);
        curl_setopt_array($other, [CURLOPT_URL => $url, CURLOPT_TIMEOUT_MS => 500]);
        // ok: call-without-timeout
        $body = curl_exec($other);
        // ok: call-without-timeout
        $person = new Client(['name' => 'Ana']);
        return $rows;
    }

    // ruleid: ignore-comment
    /** @SuppressWarnings(PHPMD.ExcessiveParameterList) */
    public function wide($a, $b)
    {
        // ruleid: ignore-comment
        // @phpstan-ignore-next-line
        return $a->missing($b);
        // ok: ignore-comment
        // PHPStan reads the return type from the interface
    }
}
