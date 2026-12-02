from app.platform.site.render import render_page, _BASE_CSS

tree = {'id':'n_r0000','type':'section','settings':{},'content':{},'children':[{'id':'n_c000','type':'columns','settings':{},'content':{},'children':[{'id':'n_col0','type':'column','settings':{},'content':{},'children':[
 {'id':'n_h100','type':'heading','settings':{'desktop':{'level':3}},'content':{'en':{'text':'Netero Lens'},'ar':{'text':'عدسة نيتيرو'}}},
 {'id':'n_t100','type':'text','settings':{},'content':{'en':{'html':'<p>450 EGP</p>'},'ar':{'html':'<p>٤٥٠ جنيه</p>'}}},
 {'id':'n_a100','type':'add_to_cart','settings':{'desktop':{}},'content':{'en':{'label':'Add to cart','product':'b2c975ac-32ac-4813-9b35-e43069616c5f'},'ar':{'label':'أضف إلى السلة','product':'b2c975ac-32ac-4813-9b35-e43069616c5f'}}}]}]}]}

for lang in ('en','ar'):
    page = render_page(tree, lang, cart_add_base='/cart/acme/shop/add')
    d = ' dir=rtl' if lang=='ar' else ''
    html = ('<!doctype html><html%s><head><meta charset=utf-8><style>%s</style>'
            '<style>body{font-family:system-ui;margin:0}.preview-frame{max-width:420px;margin:40px auto;border:1px solid #ddd;border-radius:12px;padding:20px}</style>'
            '</head><body><div class=preview-frame>%s</div></body></html>') % (d, _BASE_CSS, page)
    open('/src/addcart-%s.html' % lang, 'w').write(html)
print('OK')
