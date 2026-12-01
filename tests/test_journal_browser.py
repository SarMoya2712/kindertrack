"""Real browser journal, correction, cropping and responsive translations."""
from conftest import add_child
from browser_support import playwright
from browser_support import browser_page  # noqa: F401, F811
from test_attendance import clock  # noqa: F401, F811
from services.localization import CATALOGS


def test_manual_journal_mobile_and_translations(browser_page,authorized,app,clock):  # noqa: F811 -- imported pytest fixtures
    add_child(authorized,photos=[])
    page,origin=browser_page
    errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(origin+'/journal?date=2026-10-14')
    row=page.locator('.journal-row').first
    loads=[];page.on('load',lambda:loads.append(True))
    row.locator('[data-transition]').click()
    playwright.expect(row.locator('[data-field=status]')).to_have_text('Присутствует')
    playwright.expect(page.locator('[data-metric=currently_present] strong')).to_have_text('1')
    row.locator('[data-transition]').click()
    playwright.expect(row.locator('[data-field=status]')).to_have_text('Ушёл')
    playwright.expect(row.locator('[data-transition]')).to_be_disabled()
    assert loads==[]
    row.locator('[data-correct]').click()
    page.locator('[name=check_in]').fill('2026-10-14T08:00')
    page.locator('[name=check_out]').fill('2026-10-14T08:45')
    page.locator('[name=reason]').fill('Проверка исправления')
    page.locator('#correction-form .button:not([type=button])').click()
    playwright.expect(page.locator('#attendance-correction')).not_to_be_visible()
    playwright.expect(row.locator('[data-field=duration_seconds]')).to_have_text('0:45')
    for width,height in [(360,800),(390,844),(768,1024),(1440,1000)]:
        page.set_viewport_size({'width':width,'height':height})
        for path in ['/journal?date=2026-10-14','/','/statistics','/children/1','/children/1/edit']:
            page.goto(origin+path)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,path)
            if path.startswith('/journal') and width in (390,1440):page.screenshot(path=f'/private/tmp/kindscan-journal-{width}.png',full_page=True)
    for code,label in [('uz_lat','UZ'),('uz_cyr','ЎЗ'),('ru','RU')]:
        page.get_by_role('button',name=label,exact=True).click()
        page.goto(origin+'/journal?date=2026-10-14')
        playwright.expect(page.locator('h1')).to_have_text(CATALOGS[code]['journal'])
        playwright.expect(page.locator('[data-field=status]')).to_have_text(CATALOGS[code]['checked_out'])
    page.goto(origin+'/journal?date=2026-10-13')
    playwright.expect(page.locator('[data-transition]')).to_be_disabled()
    assert not errors


def test_optional_photo_crop_and_save(browser_page,authorized,app):  # noqa: F811 -- imported pytest fixtures
    from conftest import image_bytes
    add_child(authorized,photos=[])
    page,origin=browser_page
    page.goto(origin+'/children/1/edit')
    page.locator('#photo-upload').set_input_files({'name':'plain.png','mimeType':'image/jpeg','buffer':image_bytes().getvalue()})
    page.get_by_role('button',name=CATALOGS['ru']['crop_photo'],exact=True).click()
    playwright.expect(page.locator('dialog')).to_be_visible()
    page.locator('dialog input[type=range]').fill('1.5')
    page.locator('dialog').get_by_role('button',name=CATALOGS['ru']['save'],exact=True).click()
    playwright.expect(page.locator('dialog')).to_have_count(0)
    page.locator('.form-footer button[type=submit]').click()
    playwright.expect(page).to_have_url(origin+'/children/1')
    assert page.locator('.profile-photo').count()==1
