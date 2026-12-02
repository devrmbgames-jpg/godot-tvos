/**************************************************************************/
/*  iphone_touch_tracker.h                                                */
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

#ifndef IPHONE_TOUCH_TRACKER_H
#define IPHONE_TOUCH_TRACKER_H

// Keep this independent of UIKit so the exact sequence policy used by
// GodotView can also be exercised by the native regression tests.
template <typename Touch, int MaxTouches>
class IPhoneTouchTracker {
	static_assert(MaxTouches > 0, "A touch tracker must have at least one slot.");

	Touch slots[MaxTouches] = {};

public:
	enum {
		MAX_TOUCHES = MaxTouches,
	};

	// Only an accepted began event may allocate a slot. A rejected began must
	// remain unknown to move/end/cancel events even after input becomes ready.
	int begin(Touch p_touch, bool p_accepting_input) {
		if (!p_accepting_input || !p_touch || find(p_touch) != -1) {
			return -1;
		}
		for (int i = 0; i < MaxTouches; ++i) {
			if (!slots[i]) {
				slots[i] = p_touch;
				return i;
			}
		}
		return -1;
	}

	int find(Touch p_touch) const {
		if (!p_touch) {
			return -1;
		}
		for (int i = 0; i < MaxTouches; ++i) {
			if (slots[i] == p_touch) {
				return i;
			}
		}
		return -1;
	}

	// Remove before forwarding an end/cancel to avoid reentrant callbacks
	// observing the same touch as still active.
	int remove(Touch p_touch) {
		int index = find(p_touch);
		if (index != -1) {
			slots[index] = Touch();
		}
		return index;
	}

	Touch take(int p_index) {
		if (p_index < 0 || p_index >= MaxTouches) {
			return Touch();
		}
		Touch touch = slots[p_index];
		slots[p_index] = Touch();
		return touch;
	}

	void clear() {
		for (int i = 0; i < MaxTouches; ++i) {
			slots[i] = Touch();
		}
	}
};

#endif // IPHONE_TOUCH_TRACKER_H
