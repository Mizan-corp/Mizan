"""The employees among the files of the workspace's data (platform/exports)."""
from app.platform.exports.files import File

EMPLOYEES = """
    SELECT e.emp_code, e.name, e.position, e.monthly_salary, e.hire_date, e.is_active FROM hr_employees e
    WHERE e.tenant_id = :tid"""

FILES = (
    File("employees", "الموظفين ومرتباتهم", "Employees and their salaries", icon="UserCog", order=100, sql=EMPLOYEES, by="e.name, e.id"),
)
