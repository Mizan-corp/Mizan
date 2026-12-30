"""What the website records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import SETTINGS, Action

KIND = SETTINGS
AUDITED = {
    "site_publish.*": Action("نشر الموقع", "Published the website"),
    "site_simple_publish.publish_refused": Action("محاولة نشر الموقع ما نفعتش", "Tried to publish the website and couldn't"),
    "site_simple_publish.*": Action("نشر الموقع", "Published the website"),
    "site_simple_build.*": Action("بناء الموقع", "Built the website"),
    "site_simple_studio_opt_in.*": Action("تغيير طريقة تعديل الموقع", "Changed how the website is edited"),
    "site_simple_contact_phone.*": Action("إضافة رقم التليفون للموقع", "Added the phone to the website"),
    "site_simple_shop.*": Action("تعديل صفحة المتجر", "Changed the shop page"),
    "site_simple_menu.*": Action("تعديل قايمة الموقع", "Changed the website's menu"),
    "site_simple_google.*": Action("تعديل ظهور الموقع في جوجل", "Changed how Google shows the website"),
    "site_records.*": Action("عرض اللي ناقص على الموقع", "Put the rest on the website"),
    "site_simple_services.*": Action("تعديل خدمات الموقع", "Changed the website's services"),
    "site_simple_home_title.*": Action("تعديل عنوان الصفحة الرئيسية", "Changed the home page's title"),
    "site_simple_title_bands.*": Action("تعديل عناوين الصفحات", "Changed the pages' titles"),
    "site_simple_translate.*": Action("تعديل ترجمة الموقع", "Changed the website's translation"),
    "site_documents.*": Action("تحديث صفحات الموقع", "The website's pages were updated"),
    "site_closed.close": Action("قفل الموقع", "Closed the website"),
    "site_closed.open": Action("فتح الموقع", "Opened the website"),
    "site_customer.delete": Action("حذف حساب عميل من الموقع", "Deleted a website customer's account"),
    "site_delivery.create": Action("إضافة منطقة توصيل", "Added a delivery area"),
    "site_delivery.update": Action("تعديل منطقة توصيل", "Changed a delivery area"),
    "site_delivery.delete": Action("حذف منطقة توصيل", "Deleted a delivery area"),
    "site_delivery.*": Action("تعديل إعدادات التوصيل", "Changed the delivery settings"),
    "user.default_warehouse": Action("تغيير الفرع اللي بتطلع منه طلبات الموقع", "Changed the branch website orders leave from"),
}
