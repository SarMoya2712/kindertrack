"""Real browser UTF-8, font fallback and responsive Uzbek Latin UI."""
from browser_support import browser_page, playwright  # noqa: F401
from conftest import add_child, csrf
from services.localization import CATALOGS


def test_reformed_alphabet_fonts_and_layout(browser_page,authorized):
    add_child(authorized,photos=[])
    authorized.post('/language/uz_lat',data={'csrf_token':csrf(authorized)})
    page,origin=browser_page
    errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(origin+'/')
    page.get_by_role('button',name='UZ',exact=True).click()
    for width in [360,768,1440]:
        page.set_viewport_size({'width':width,'height':950})
        for path in ['/','/children','/children/1','/children/1/edit','/journal','/statistics','/groups']:
            page.goto(origin+path)
            assert page.locator('html').get_attribute('lang')=='uz-Latn'
            assert page.evaluate('document.characterSet')=='UTF-8'
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,path)
            assert '\ufffd' not in page.locator('body').inner_text()
            if path=='/children/1/edit':
                playwright.expect(page.locator('[name=gender] option[value=male]')).to_have_text('Öğil bola')
            if path=='/' and width in [360,1440]:
                page.screenshot(path=f'/private/tmp/kindscan-alphabet-{width}.png',full_page=True)
    # Inspect actual platform fonts used for all upper/lowercase reform letters.
    page.evaluate("""() => {
        const probe=document.createElement('p');probe.id='alphabet-font-probe';
        probe.textContent='ÖöĞğŞşÇç';document.querySelector('main').append(probe);
    }""")
    page.locator('#alphabet-font-probe').scroll_into_view_if_needed()
    page.screenshot(path='/private/tmp/kindscan-alphabet-fonts.png')
    cdp=page.context.new_cdp_session(page)
    cdp.send('DOM.enable');cdp.send('CSS.enable')
    root=cdp.send('DOM.getDocument')['root']['nodeId']
    node=cdp.send('DOM.querySelector',{'nodeId':root,'selector':'#alphabet-font-probe'})['nodeId']
    fonts=cdp.send('CSS.getPlatformFontsForNode',{'nodeId':node})['fonts']
    assert sum(font['glyphCount'] for font in fonts)>=8
    assert all('lastresort' not in font['familyName'].lower() for font in fonts)
    print('Alphabet platform fonts:',[(font['familyName'],font['glyphCount']) for font in fonts])
    page.locator('#alphabet-font-probe').evaluate('(element)=>element.remove()')
    page.goto(origin+'/journal')
    page.locator('[data-mark=absent]').click()
    page.locator('[data-correct]').click()
    playwright.expect(page.locator('#attendance-correction')).to_be_visible()
    playwright.expect(page.locator('#attendance-correction')).to_contain_text(CATALOGS['uz_lat']['correction_reason'])
    assert not errors
