import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

const chunkSize = 65536;
const maxRowBytes = 106;

class Statistics {
  Statistics(this.minimum) : maximum = minimum, sum = minimum, count = 1;

  int minimum;
  int maximum;
  int sum;
  int count;

  void add(int value) {
    if (value < minimum) minimum = value;
    if (value > maximum) maximum = value;
    sum += value;
    count++;
  }
}

int digit(int value) {
  if (value < 48 || value > 57) {
    throw const FormatException('expected a decimal digit in the temperature');
  }
  return value - 48;
}

int temperature(Uint8List data, int start, int end) {
  if (start == end) throw const FormatException('missing temperature');
  final negative = data[start] == 45;
  if (negative) start++;
  final length = end - start;
  if ((length != 3 && length != 4) || data[end - 2] != 46) {
    throw const FormatException(
      'expected a temperature with one decimal place',
    );
  }
  var whole = digit(data[start]);
  if (length == 4) whole = whole * 10 + digit(data[start + 1]);
  final value = whole * 10 + digit(data[end - 1]);
  return negative ? -value : value;
}

void aggregateRow(
  Map<String, Statistics> stations,
  Uint8List data,
  int start,
  int end,
) {
  var separator = start;
  while (separator < end && data[separator] != 59) {
    separator++;
  }
  if (separator == start || separator == end || separator - start > 100) {
    throw const FormatException('invalid station name');
  }
  final value = temperature(data, separator + 1, end);
  final nameBytes = Uint8List.sublistView(data, start, separator);
  final decoded = utf8.decode(nameBytes);
  // The decoder strips a leading BOM. Here those bytes belong to the name.
  final hasBom =
      nameBytes.length >= 3 &&
      nameBytes[0] == 0xef &&
      nameBytes[1] == 0xbb &&
      nameBytes[2] == 0xbf;
  final name = hasBom ? '\uFEFF$decoded' : decoded;
  final stats = stations[name];
  if (stats == null) {
    stations[name] = Statistics(value);
  } else {
    stats.add(value);
  }
}

Map<String, Statistics> aggregate(String path) {
  final stations = <String, Statistics>{};
  final file = File(path).openSync();
  final data = Uint8List(chunkSize + maxRowBytes);
  var tail = 0;
  try {
    while (true) {
      final count = file.readIntoSync(data, tail, tail + chunkSize);
      if (count == 0) {
        if (tail > 0) aggregateRow(stations, data, 0, tail);
        return stations;
      }
      final end = tail + count;
      var start = 0;
      for (var index = 0; index < end; index++) {
        if (data[index] == 10) {
          aggregateRow(stations, data, start, index);
          start = index + 1;
        }
      }
      tail = end - start;
      if (tail > maxRowBytes) {
        throw const FormatException('row exceeds the 1BRC size limit');
      }
      data.setRange(0, tail, data, start);
    }
  } finally {
    file.closeSync();
  }
}

int roundedMean(int sum, int count) {
  final quotient = sum ~/ count;
  final remainder = sum.remainder(count);
  final half = count ~/ 2;
  if (remainder >= count - half) return quotient + 1;
  if (remainder < -half) return quotient - 1;
  return quotient;
}

String decimal(int value) {
  final magnitude = value.abs();
  final sign = value < 0 ? '-' : '';
  return '$sign${magnitude ~/ 10}.${magnitude % 10}';
}

void main(List<String> args) {
  try {
    if (args.length != 1) {
      throw const FormatException('usage: one-billion-rows measurements.txt');
    }
    final stations = aggregate(args.single);
    final names = stations.keys.toList()..sort();
    final output = StringBuffer('{');
    for (var i = 0; i < names.length; i++) {
      if (i > 0) output.write(', ');
      final name = names[i];
      final stats = stations[name]!;
      final mean = roundedMean(stats.sum, stats.count);
      output.write(
        '$name=${decimal(stats.minimum)}/${decimal(mean)}/${decimal(stats.maximum)}',
      );
    }
    stdout.writeln('$output}');
  } on Exception catch (error) {
    stderr.writeln('1BRC failed: $error');
    exitCode = 1;
  }
}
