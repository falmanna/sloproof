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
        $ch = curl_init();
        // ruleid: tls-verification-off
        curl_setopt($ch, CURLOPT_SSL_VERIFYPEER, false);
        // ruleid: tls-verification-off
        Http::withoutVerifying()->get('https://example.test');
        // ok: tls-verification-off
        Http::get('https://example.test');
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
