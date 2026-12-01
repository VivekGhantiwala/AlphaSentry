import { readFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';
import { openFixture } from './workspace-fixture';

for (const width of [1440, 390]) {
  test(`Signal Room at ${width}px`, { tag: '@visual' }, async ({ page }, info) => {
    await page.setViewportSize({width, height: width === 390 ? 844 : 1000});
    await openFixture(page);
    await expect(page.locator('.chart-canvas canvas').first()).toBeVisible();
    await expect(page.getByText('Research unavailable', {exact: true})).toBeVisible();
    await page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.allSettled(document.getAnimations().map(animation => animation.finished));
    });
    const capture = {fullPage: true, animations: 'disabled' as const, mask: [page.locator('.chart-canvas canvas:visible')]};
    // Prime text rasterization on the same surface used for the reference frame.
    await page.screenshot(capture);
    const name = `signal-room-${width}.png`;
    await expect(page).toHaveScreenshot(name, {...capture, maxDiffPixelRatio: 0.001});
    // A threshold pass alone is not evidence of zero changed pixels.
    if (process.env.VISUAL_EXACT === '1') {
      const baseline = await readFile(info.snapshotPath(name, {kind: 'screenshot'}));
      expect((await page.screenshot({...capture, path: info.outputPath('exact-actual.png')})).equals(baseline), 'masked PNG is byte-identical').toBe(true);
      console.log(`${info.project.name} ${width}px: masked PNG byte-identical`);
    }
  });
}
