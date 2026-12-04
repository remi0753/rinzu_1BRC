package main

import (
	"bufio"
	"bytes"
	"errors"
	"fmt"
	"io"
	"os"
	"sort"
	"strconv"
	"unicode/utf8"
)

const chunkSize = 65536

type statistics struct {
	minimum, maximum, sum, count int64
}

func (s *statistics) add(value int64) {
	if s.count == 0 || value < s.minimum {
		s.minimum = value
	}
	if s.count == 0 || value > s.maximum {
		s.maximum = value
	}
	s.sum += value
	s.count++
}

func temperature(text []byte) (int64, error) {
	negative := len(text) > 0 && text[0] == '-'
	if negative {
		text = text[1:]
	}
	if (len(text) != 3 && len(text) != 4) || text[len(text)-2] != '.' {
		return 0, errors.New("expected a temperature with one decimal place")
	}
	var value int64
	for index, digit := range text {
		if index == len(text)-2 {
			continue
		}
		if digit < '0' || digit > '9' {
			return 0, errors.New("expected a decimal digit in the temperature")
		}
		value = value*10 + int64(digit-'0')
	}
	if negative {
		value = -value
	}
	return value, nil
}

func aggregate(path string) (stations map[string]*statistics, err error) {
	file, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer func() { err = errors.Join(err, file.Close()) }()
	reader := bufio.NewReaderSize(file, chunkSize)
	stations = make(map[string]*statistics)
	for {
		row, readErr := reader.ReadSlice('\n')
		if readErr != nil && readErr != io.EOF {
			return nil, readErr
		}
		if len(row) > 0 {
			name, raw, found := bytes.Cut(bytes.TrimSuffix(row, []byte{'\n'}), []byte{';'})
			if !found || len(name) < 1 || len(name) > 100 {
				return nil, errors.New("invalid station name")
			}
			value, parseErr := temperature(raw)
			if parseErr != nil {
				return nil, parseErr
			}
			stats := stations[string(name)]
			if stats == nil {
				if !utf8.Valid(name) {
					return nil, errors.New("station name is not UTF-8")
				}
				stats = &statistics{}
				stations[string(name)] = stats
			}
			stats.add(value)
		}
		if readErr == io.EOF {
			return stations, nil
		}
	}
}

func utf16Order(b byte) byte {
	// Java sorts supplementary characters before U+E000 through U+FFFF.
	if b == 0xee || b == 0xef {
		return b + 7
	}
	return b
}

func before(left, right string) bool {
	for i := 0; i < len(left) && i < len(right); i++ {
		if left[i] != right[i] {
			return utf16Order(left[i]) < utf16Order(right[i])
		}
	}
	return len(left) < len(right)
}

func roundedMean(sum, count int64) int64 {
	quotient, remainder := sum/count, sum%count
	half := count / 2
	if remainder >= count-half {
		return quotient + 1
	}
	if remainder < -half {
		return quotient - 1
	}
	return quotient
}

func decimal(value int64) string {
	if value < 0 {
		return "-" + decimal(-value)
	}
	return strconv.FormatInt(value/10, 10) + "." + strconv.FormatInt(value%10, 10)
}

func show(stations map[string]*statistics) error {
	names := make([]string, 0, len(stations))
	for name := range stations {
		names = append(names, name)
	}
	sort.Slice(names, func(i, j int) bool { return before(names[i], names[j]) })
	out := bufio.NewWriter(os.Stdout)
	fmt.Fprint(out, "{")
	for index, name := range names {
		if index > 0 {
			fmt.Fprint(out, ", ")
		}
		stats := stations[name]
		fmt.Fprintf(out, "%s=%s/%s/%s", name, decimal(stats.minimum), decimal(roundedMean(stats.sum, stats.count)), decimal(stats.maximum))
	}
	fmt.Fprintln(out, "}")
	return out.Flush()
}

func generate(path string, rows int64) (err error) {
	file, err := os.Create(path)
	if err != nil {
		return err
	}
	defer func() { err = errors.Join(err, file.Close()) }()
	out := bufio.NewWriterSize(file, 1<<20)
	prefixes := []string{"A Coruña", "Aswan", "Brisbane", "Cape Town", "Galway", "東京", "Ulaanbaatar", "Łódź", "São Tomé"}
	const stationCount = 413
	var names [stationCount]string
	var totals [stationCount]statistics
	for i := range names {
		names[i] = fmt.Sprintf("%s %03d", prefixes[i%len(prefixes)], i)
	}
	var readings [1999]string
	for i := range readings {
		readings[i] = decimal(int64(i) - 999)
	}
	state := uint64(0x60bee2bee120fc15)
	for i := int64(0); i < rows; i++ {
		state ^= state << 13
		state ^= state >> 7
		state ^= state << 17
		station := (state >> 32) % stationCount
		reading := int64(uint32(state) % 1999)
		row := out.AvailableBuffer()
		row = append(row, names[station]...)
		row = append(row, ';')
		row = append(row, readings[reading]...)
		row = append(row, '\n')
		if _, err := out.Write(row); err != nil {
			return err
		}
		totals[station].add(reading - 999)
	}
	if err := out.Flush(); err != nil {
		return err
	}
	stations := make(map[string]*statistics, stationCount)
	for i, name := range names {
		if totals[i].count > 0 {
			stations[name] = &totals[i]
		}
	}
	return show(stations)
}

func run(args []string) error {
	if len(args) == 3 && args[0] == "--generate" {
		rows, err := strconv.ParseInt(args[1], 10, 64)
		if err != nil || rows < 1 || rows > 1_000_000_000 {
			return errors.New("row count must be between 1 and 1000000000")
		}
		return generate(args[2], rows)
	}
	if len(args) != 1 {
		return errors.New("usage: one-billion-rows measurements.txt")
	}
	stations, err := aggregate(args[0])
	if err != nil {
		return err
	}
	return show(stations)
}

func main() {
	if err := run(os.Args[1:]); err != nil {
		fmt.Fprintln(os.Stderr, "1BRC failed:", err)
		os.Exit(1)
	}
}
