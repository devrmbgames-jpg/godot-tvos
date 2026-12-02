/**************************************************************************/
/*  test_iphone_touch_tracker_arc.mm                                      */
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

#import <Foundation/Foundation.h>

#include <cstdio>

// Match GodotView's Objective-C++ ivar ownership, using Foundation objects
// instead of synthesizing UIKit touches or mocking the input engine.
@interface TouchTrackerOwner : NSObject {
@public
	IPhoneTouchTracker<NSObject *, 3> touches;
}
@end

@implementation TouchTrackerOwner
@end

namespace {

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

void test_accepted_touch_is_retained_until_remove() {
	TouchTrackerOwner *owner = [TouchTrackerOwner new];
	__weak NSObject *observed = nil;
	@autoreleasepool {
		NSObject *touch = [NSObject new];
		observed = touch;
		CHECK(owner->touches.begin(touch, true) == 0);
	}
	@autoreleasepool {
		CHECK(observed != nil);
		CHECK(owner->touches.find(observed) == 0);
		CHECK(owner->touches.remove(observed) == 0);
	}
	CHECK(observed == nil);
}

void test_ignored_touch_is_not_retained() {
	TouchTrackerOwner *owner = [TouchTrackerOwner new];
	__weak NSObject *observed = nil;
	@autoreleasepool {
		NSObject *touch = [NSObject new];
		observed = touch;
		CHECK(owner->touches.begin(touch, false) == -1);
	}
	CHECK(observed == nil);
}

void test_take_keeps_touch_alive_for_cancellation_callback() {
	TouchTrackerOwner *owner = [TouchTrackerOwner new];
	__weak NSObject *observed = nil;
	@autoreleasepool {
		NSObject *touch = [NSObject new];
		observed = touch;
		CHECK(owner->touches.begin(touch, true) == 0);
	}
	@autoreleasepool {
		NSObject *taken = owner->touches.take(0);
		CHECK(taken != nil);
		CHECK(observed == taken);
		CHECK(owner->touches.find(taken) == -1);
		CHECK(owner->touches.take(0) == nil);
	}
	CHECK(observed == nil);
}

void test_clear_releases_all_retained_touches() {
	TouchTrackerOwner *owner = [TouchTrackerOwner new];
	__weak NSObject *first = nil;
	__weak NSObject *second = nil;
	@autoreleasepool {
		NSObject *touch1 = [NSObject new];
		NSObject *touch2 = [NSObject new];
		first = touch1;
		second = touch2;
		CHECK(owner->touches.begin(touch1, true) == 0);
		CHECK(owner->touches.begin(touch2, true) == 1);
	}
	@autoreleasepool {
		CHECK(first != nil);
		CHECK(second != nil);
		owner->touches.clear();
	}
	CHECK(first == nil);
	CHECK(second == nil);
}

void test_owner_destruction_releases_retained_touch() {
	__weak NSObject *observed = nil;
	@autoreleasepool {
		TouchTrackerOwner *owner = [TouchTrackerOwner new];
		NSObject *touch = [NSObject new];
		observed = touch;
		CHECK(owner->touches.begin(touch, true) == 0);
	}
	CHECK(observed == nil);
}

} // namespace

int main() {
	@autoreleasepool {
		test_accepted_touch_is_retained_until_remove();
		test_ignored_touch_is_not_retained();
		test_take_keeps_touch_alive_for_cancellation_callback();
		test_clear_releases_all_retained_touches();
		test_owner_destruction_releases_retained_touch();
	}

	std::printf("iOS touch tracker ARC: %d checks, %d failures\n", checks, failures);
	return failures == 0 ? 0 : 1;
}
