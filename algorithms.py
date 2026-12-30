"""Hand-written algorithms used by the rest of the program."""


def merge_sort(items, key=lambda item: item, reverse=False):
    """Return a new, stably sorted list. Time O(n log n), space O(n)."""
    if len(items) <= 1:
        return list(items)
    middle = len(items) // 2
    left = merge_sort(items[:middle], key, reverse)
    right = merge_sort(items[middle:], key, reverse)

    merged = []
    i = j = 0
    while i < len(left) and j < len(right):
        a, b = key(left[i]), key(right[j])
        # Taking from the left on a tie is what keeps the sort stable.
        take_left = a >= b if reverse else a <= b
        if take_left:
            merged.append(left[i])
            i += 1
        else:
            merged.append(right[j])
            j += 1
    return merged + left[i:] + right[j:]


def lower_bound(items, target, key=lambda item: item):
    """Binary search: first index whose key >= target. Time O(log n)."""
    low, high = 0, len(items)
    while low < high:
        middle = (low + high) // 2
        if key(items[middle]) < target:
            low = middle + 1
        else:
            high = middle
    return low


class PriorityQueue:
    """Binary min-heap. Push and pop are O(log n); peek is O(1)."""

    def __init__(self):
        self._heap = []
        self._sequence = 0

    def __len__(self):
        return len(self._heap)

    def push(self, priority, item):
        # The sequence number makes equal priorities first in, first out.
        self._heap.append((priority, self._sequence, item))
        self._sequence += 1
        self._sift_up(len(self._heap) - 1)

    def peek(self):
        if not self._heap:
            raise IndexError("Priority queue is empty")
        return self._heap[0][2]

    def pop(self):
        item = self.peek()
        last = self._heap.pop()
        if self._heap:
            self._heap[0] = last
            self._sift_down(0)
        return item

    def _less(self, a, b):
        return self._heap[a][:2] < self._heap[b][:2]

    def _swap(self, a, b):
        self._heap[a], self._heap[b] = self._heap[b], self._heap[a]

    def _sift_up(self, index):
        while index > 0:
            parent = (index - 1) // 2
            if not self._less(index, parent):
                return
            self._swap(index, parent)
            index = parent

    def _sift_down(self, index):
        while True:
            smallest = index
            for child in (2 * index + 1, 2 * index + 2):
                if child < len(self._heap) and self._less(child, smallest):
                    smallest = child
            if smallest == index:
                return
            self._swap(index, smallest)
            index = smallest