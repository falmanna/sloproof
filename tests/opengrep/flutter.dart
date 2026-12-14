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
