"""What downloading the workspace's data records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action, Detail


def _files() -> dict[str, tuple[str, str]]:
    from app.platform.exports.files import by_module

    return {file.name: (file.name, file.name_en) for _, file in by_module()}


DETAILS = {"files": Detail("الملفات", "Files", words=_files)}
AUDITED = {
    "data.download": Action("تنزيل بيانات المحل", "Downloaded the shop's data", shows="files"),
    "workspace.samples_removed": Action("مسح البيانات التجريبية", "Removed the sample data"),
}
