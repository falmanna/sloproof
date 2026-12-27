// ruleid: ignore-comment
// ignore_for_file: avoid_print

int total(List<int> values) {
  // ruleid: ignore-comment
  // ignore: prefer_final_locals
  var sum = 0;
  // ruleid: ignore-comment
  /// ignore: unused_local_variable
  var unused = 0;
  // ok: ignore-comment
  // the sum stays an integer while every value is one
  for (final value in values) {
    sum += value;
  }
  return sum;
}

Future<void> load(Uri url) async {
  // ruleid: call-without-timeout
  final bare = Dio(BaseOptions(baseUrl: url.toString()));
  // ruleid: call-without-timeout
  final half = Dio(BaseOptions(baseUrl: '$url', connectTimeout: const Duration(seconds: 5)));
  final dio = Dio(
    // ok: call-without-timeout
    BaseOptions(
      baseUrl: 'https://api.example.com',
      connectTimeout: const Duration(seconds: 5),
      receiveTimeout: const Duration(seconds: 5),
    ),
  );
  // ruleid: call-without-timeout
  await http.post(
    Uri.parse('https://api.example.com/orders'),
    headers: headers(), // the user's token
  );
  // ok: call-without-timeout
  // the old client called http.get(url) here
  // ruleid: call-without-timeout
  await http.get(url);
  // ok: call-without-timeout
  await http.get(url, headers: headers()).timeout(const Duration(seconds: 5));
  // ruleid: call-without-timeout
  final late = Dio();
}
