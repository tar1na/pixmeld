"""List installed distributions and the locations of their shipped notices."""

import json
from importlib.metadata import distributions


def inventory():
    records = []
    for dist in distributions():
        notices = [
            str(f)
            for f in dist.files or []
            if any(
                word in f.name.lower()
                for word in ("license", "copying", "notice", "copyright")
            )
        ]
        records.append(
            {
                "package": dist.metadata["Name"],
                "version": dist.version,
                "license": dist.metadata.get("License-Expression")
                or dist.metadata.get("License"),
                "sources": dist.metadata.get_all("Project-URL", []),
                "notice_files": notices,
            }
        )
    return sorted(records, key=lambda item: item["package"].lower())


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2))
