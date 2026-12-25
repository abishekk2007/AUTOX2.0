import { expect, test } from '@playwright/test'

test('dashboard and navigation work at the current viewport', async ({
  page,
  isMobile,
}) => {
  await page.goto('/')
  await expect(
    page.getByRole('heading', { name: 'Attendance dashboard' }),
  ).toBeVisible()
  await expect(
    page.getByRole('heading', { name: 'Service unavailable' }),
  ).toBeVisible()
  if (isMobile) {
    await page.getByRole('button', { name: 'Open navigation' }).click()
  }
  await page
    .getByRole('navigation', { name: 'Main navigation' })
    .getByRole('link', { name: 'Captured messages' })
    .click()
  await expect(
    page.getByRole('heading', { name: 'Captured messages', level: 1 }),
  ).toBeVisible()
  await page.getByRole('link', { name: 'Go to administrator login' }).click()
  await expect(
    page.getByRole('heading', { name: 'Administrator login' }),
  ).toBeVisible()
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText('Enter your email address.')).toBeVisible()
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy()
})
