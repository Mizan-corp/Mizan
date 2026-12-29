"""What the website records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action

AUDITED = {
    "site_publish.*": Action("نشر الموقع", "Published the website"),
    "site_simple_publish.publish_refused": Action("حاول ينشر الموقع واترفض", "Tried to publish the website and couldn't"),
    "site_simple_publish.*": Action("نشر الموقع", "Published the website"),
    "site_simple_build.*": Action("بنى الموقع", "Built the website"),
    "site_simple_studio_opt_in.*": Action("غيّر طريقة تعديل الموقع", "Changed how the website is edited"),
    "site_simple_contact_phone.*": Action("أضاف رقم التليفون للموقع", "Added the phone to the website"),
    "site_simple_shop.*": Action("عدّل صفحة المتجر", "Changed the shop page"),
    "site_simple_menu.*": Action("عدّل قايمة الموقع", "Changed the website's menu"),
    "site_simple_google.*": Action("عدّل ظهور الموقع في جوجل", "Changed how Google shows the website"),
    "site_simple_services.*": Action("عدّل خدمات الموقع", "Changed the website's services"),
    "site_simple_home_title.*": Action("عدّل عنوان الصفحة الرئيسية", "Changed the home page's title"),
    "site_simple_title_bands.*": Action("عدّل عناوين الصفحات", "Changed the pages' titles"),
    "site_simple_translate.*": Action("عدّل ترجمة الموقع", "Changed the website's translation"),
    "site_documents.*": Action("اتحدّثت صفحات الموقع", "The website's pages were updated"),
    "site_customer.delete": Action("حذف حساب عميل من الموقع", "Deleted a website customer's account"),
    "site_delivery.create": Action("أضاف منطقة توصيل", "Added a delivery area"),
    "site_delivery.update": Action("عدّل منطقة توصيل", "Changed a delivery area"),
    "site_delivery.delete": Action("حذف منطقة توصيل", "Deleted a delivery area"),
    "site_delivery.*": Action("عدّل إعدادات التوصيل", "Changed the delivery settings"),
    "user.default_warehouse": Action("غيّر الفرع اللي بتطلع منه طلبات الموقع", "Changed the branch website orders leave from"),
}
