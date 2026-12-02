from browser_support import playwright
from browser_support import browser_page  # noqa: F401
from conftest import add_child
from services.localization import CATALOGS


def test_gender_form_counts_filter_and_responsive(browser_page,authorized,app):
    add_child(authorized,photos=[],overrides={'gender':'female'})
    page,origin=browser_page
    errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
    for width in [360,768,1440]:
        page.set_viewport_size({'width':width,'height':950})
        for path in ['/','/groups','/groups/1','/children?gender=female','/children/1','/children/1/edit']:
            page.goto(origin+path)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,path)
            if path=='/':
                card=page.locator('[data-metric=total_children]')
                playwright.expect(card.locator('[data-gender-count=female]')).to_have_text('1')
                assert card.locator('[data-gender-segment=female]').get_attribute('width')=='100.0'
                assert card.locator('.gender-bar').bounding_box()['width']>0
                if width in [360,1440]:page.screenshot(path=f'/private/tmp/kindscan-gender-{width}.png',full_page=True)
    page.goto(origin+'/children/new')
    assert page.locator('[name=gender]').get_attribute('required') is not None
    assert page.locator('[name=gender]').input_value()==''
    for code,label in [('uz_lat','UZ'),('uz_cyr','ЎЗ'),('ru','RU')]:
        page.get_by_role('button',name=label,exact=True).click()
        page.goto(origin+'/children/1/edit')
        playwright.expect(page.locator('[name=gender] option[value=female]')).to_have_text(CATALOGS[code]['gender_female'])
    page.locator('[name=gender]').select_option('male')
    page.locator('.form-footer button[type=submit]').click()
    playwright.expect(page).to_have_url(origin+'/children/1')
    page.goto(origin+'/')
    playwright.expect(page.locator('[data-gender-count=male]')).to_have_text('1')
    assert not errors
