/**************************************************************************/
/*  test_iphone_touch_tracker.cpp                                         */
/**************************************************************************/
/*                         This file is part of:                          */
/*                             GODOT ENGINE                               */
/*                        https://godotengine.org                         */
/**************************************************************************/
/* Copyright (c) 2014-present Godot Engine contributors (see AUTHORS.md). */
/* Copyright (c) 2007-2014 Juan Linietsky, Ariel Manzur.                  */
/*                                                                        */
/* Permission is hereby granted, free of charge, to any person obtaining  */
/* a copy of this software and associated documentation files (the        */
/* "Software"), to deal in the Software without restriction, including    */
/* without limitation the rights to use, copy, modify, merge, publish,    */
/* distribute, sublicense, and/or sell copies of the Software, and to     */
/* permit persons to whom the Software is furnished to do so, subject to  */
/* the following conditions:                                              */
/*                                                                        */
/* The above copyright notice and this permission notice shall be         */
/* included in all copies or substantial portions of the Software.        */
/*                                                                        */
/* THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,        */
/* EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF     */
/* MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. */
/* IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY   */
/* CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT,   */
/* TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE      */
/* SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.                 */
/**************************************************************************/

#include "../iphone_touch_tracker.h"

#include <cstdio>

namespace {

struct TouchToken {};
using Tracker = IPhoneTouchTracker<TouchToken *, 3>;

int checks = 0;
int failures = 0;

#define CHECK(m_condition)                                                         \
	do {                                                                           \
		++checks;                                                                  \
		if (!(m_condition)) {                                                      \
			++failures;                                                            \
			std::fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #m_condition); \
		}                                                                          \
	} while (false)

void test_early_sequence_stays_ignored() {
	Tracker tracker;
	TouchToken early;
	TouchToken normal;

	CHECK(tracker.begin(&early, false) == -1);
	// Input has now become ready. Neither a move nor an end may create an ID.
	CHECK(tracker.find(&early) == -1);
	CHECK(tracker.remove(&early) == -1);
	CHECK(tracker.begin(&normal, true) == 0);
	CHECK(tracker.find(&normal) == 0);
	CHECK(tracker.remove(&normal) == 0);
	CHECK(tracker.find(&normal) == -1);
	// A genuinely new began can reuse the same UIKit object address later.
	CHECK(tracker.begin(&early, true) == 0);
	CHECK(tracker.remove(&early) == 0);
}

void test_partial_cancellation_preserves_other_fingers() {
	Tracker tracker;
	TouchToken first;
	TouchToken second;
	TouchToken replacement;

	CHECK(tracker.begin(&first, true) == 0);
	CHECK(tracker.begin(&second, true) == 1);
	CHECK(tracker.remove(&first) == 0);
	CHECK(tracker.find(&first) == -1);
	CHECK(tracker.find(&second) == 1);
	CHECK(tracker.begin(&replacement, true) == 0);
	CHECK(tracker.find(&second) == 1);
	CHECK(tracker.remove(&second) == 1);
	CHECK(tracker.find(&replacement) == 0);
}

void test_duplicate_and_unknown_events_do_not_consume_slots() {
	Tracker tracker;
	TouchToken first;
	TouchToken second;
	TouchToken third;
	TouchToken unknown;

	CHECK(tracker.find(&unknown) == -1);
	CHECK(tracker.remove(&unknown) == -1);
	CHECK(tracker.begin(nullptr, true) == -1);
	CHECK(tracker.find(nullptr) == -1);
	CHECK(tracker.remove(nullptr) == -1);
	CHECK(tracker.begin(&first, true) == 0);
	CHECK(tracker.begin(&first, true) == -1);
	CHECK(tracker.find(&first) == 0);
	CHECK(tracker.begin(&second, true) == 1);
	CHECK(tracker.begin(&third, true) == 2);
	CHECK(tracker.begin(&unknown, true) == -1);
	CHECK(tracker.find(&unknown) == -1);
	CHECK(tracker.remove(&second) == 1);
	CHECK(tracker.begin(&unknown, true) == 1);
	CHECK(tracker.find(&first) == 0);
	CHECK(tracker.find(&third) == 2);
}

void test_release_removes_identity_before_callback() {
	Tracker tracker;
	TouchToken released;
	TouchToken next;

	CHECK(tracker.begin(&released, true) == 0);
	const int released_id = tracker.remove(&released);
	// These checks model what a reentrant callback can observe after remove.
	CHECK(released_id == 0);
	CHECK(tracker.find(&released) == -1);
	CHECK(tracker.remove(&released) == -1);
	CHECK(tracker.begin(&next, true) == released_id);
	CHECK(tracker.find(&next) == 0);
}

void test_stop_takes_each_accepted_touch_once() {
	Tracker tracker;
	TouchToken accepted[3];
	TouchToken rejected_during_stop;

	for (int i = 0; i < Tracker::MAX_TOUCHES; ++i) {
		CHECK(tracker.begin(&accepted[i], true) == i);
	}

	int cancelled_count = 0;
	for (int i = 0; i < Tracker::MAX_TOUCHES; ++i) {
		TouchToken *touch = tracker.take(i);
		CHECK(touch == &accepted[i]);
		CHECK(tracker.find(touch) == -1);
		CHECK(tracker.take(i) == nullptr);
		// A stop must close the input gate before invoking cancellation callbacks.
		CHECK(tracker.begin(&rejected_during_stop, false) == -1);
		++cancelled_count;
	}
	CHECK(cancelled_count == 3);
	CHECK(tracker.find(&rejected_during_stop) == -1);
	CHECK(tracker.begin(&accepted[0], true) == 0);
}

void test_clear_and_invalid_take_preserve_bounds() {
	Tracker tracker;
	TouchToken first;
	TouchToken second;

	CHECK(tracker.begin(&first, true) == 0);
	CHECK(tracker.begin(&second, true) == 1);
	CHECK(tracker.take(-1) == nullptr);
	CHECK(tracker.take(Tracker::MAX_TOUCHES) == nullptr);
	CHECK(tracker.find(&first) == 0);
	CHECK(tracker.find(&second) == 1);
	tracker.clear();
	CHECK(tracker.find(&first) == -1);
	CHECK(tracker.find(&second) == -1);
	CHECK(tracker.take(0) == nullptr);
	CHECK(tracker.begin(&second, true) == 0);
}

} // namespace

int main() {
	test_early_sequence_stays_ignored();
	test_partial_cancellation_preserves_other_fingers();
	test_duplicate_and_unknown_events_do_not_consume_slots();
	test_release_removes_identity_before_callback();
	test_stop_takes_each_accepted_touch_once();
	test_clear_and_invalid_take_preserve_bounds();

	std::printf("iOS touch tracker: %d checks, %d failures\n", checks, failures);
	return failures == 0 ? 0 : 1;
}
