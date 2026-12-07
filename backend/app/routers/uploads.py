from fastapi import HTTPException, UploadFile

from biometrics.config import MAX_IMAGE_BYTES


async def read_image(upload: UploadFile) -> bytes:
    content = await upload.read(MAX_IMAGE_BYTES + 1)
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image exceeds 10 MB")
    if not content:
        raise HTTPException(422, "Empty image")
    return content
