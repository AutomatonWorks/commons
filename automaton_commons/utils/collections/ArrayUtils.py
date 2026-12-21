from __future__ import annotations


class ArrayUtils:

    @staticmethod
    def Contains(array, value) -> bool:
        for v in array:
            if v == value:
                return True
        return False

    @staticmethod
    def SortAsc(arr: list) -> list:
        length = len(arr)
        for i in range(length - 1):
            for j in range(i + 1, length):
                if arr[i] > arr[j]:
                    arr[i], arr[j] = arr[j], arr[i]
        return arr

    @staticmethod
    def SortDesc(arr: list) -> list:
        length = len(arr)
        for i in range(length - 1):
            for j in range(i + 1, length):
                if arr[i] < arr[j]:
                    arr[i], arr[j] = arr[j], arr[i]
        return arr
