"""可选的实验素材下载器。已有文件只校验，不覆盖。"""

import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx

FILES = {
    "lab/D.pdf": (
        "https://arxiv.org/pdf/2205.13504v3",
        "97abddd1821cc72942c8d7ddde7e99466bb91f1bddc37c2b54e0e97be7b5be1b",
    ),
    "lab/P.pdf": (
        "https://arxiv.org/pdf/2211.14730v2",
        "ffd4021d25b4959883242f256b0fe4ec42f477f66db78c61bfacf7baa7848b0e",
    ),
}
for folder, repo, weights, tokenizer in [
    (
        "reranker",
        "cross-encoder/ms-marco-MiniLM-L6-v2",
        "5d3e70fd0c9ff14b9b5169a51e957b7a9c74897afd0a35ce4bd318150c1d4d4a",
        "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    ),
    (
        "embedder",
        "sentence-transformers/all-MiniLM-L6-v2",
        "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452",
        "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    ),
]:
    base = f"https://huggingface.co/{repo}/resolve/main/"
    FILES[folder + "/model.onnx"] = (base + "onnx/model.onnx", weights)
    FILES[folder + "/tokenizer.json"] = (base + "tokenizer.json", tokenizer)


def check(path, digest):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError(f"{path} 内容与评测版本不一致")


def main():
    for name, (url, digest) in FILES.items():
        path = Path("artifacts") / name
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=path.parent) as f:
                with httpx.stream(
                    "GET", url, timeout=90, follow_redirects=True
                ) as response:
                    response.raise_for_status()
                    for block in response.iter_bytes():
                        f.write(block)
                f.flush()
                check(Path(f.name), digest)
                path.hardlink_to(f.name)
        check(path, digest)
        print("SHA256 OK", path)


if __name__ == "__main__":
    main()
