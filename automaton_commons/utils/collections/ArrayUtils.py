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
        arr.sort()
        return arr

    @staticmethod
    def SortDesc(arr: list) -> list:
        arr.sort(reverse=True)
        return arr
