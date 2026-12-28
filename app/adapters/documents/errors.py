"""첨부를 읽지 못한 까닭."""


class UnreadableAssetError(ValueError):
    """손상, 지원 불가, 크기 초과."""


class LockedAssetError(UnreadableAssetError):
    """암호나 배포용 잠금이 걸려 있다."""
