// SPDX-License-Identifier: GPL-2.0-only
/* STX1090 only. Physical line names avoid guessing the module's wiring. */
#include <linux/delay.h>
#include <linux/err.h>
#include <linux/gpio/consumer.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>

static int stx1090_fm650_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct gpio_desc *p15, *p16, *p07, *p04;
	int ret;

	/* Claim all lines before driving any. They stay owned for this boot. */
	p15 = devm_gpiod_get(dev, "p1-5", GPIOD_ASIS);
	if (IS_ERR(p15))
		return dev_err_probe(dev, PTR_ERR(p15), "P1_5 unavailable\n");
	p16 = devm_gpiod_get(dev, "p1-6", GPIOD_ASIS);
	if (IS_ERR(p16))
		return dev_err_probe(dev, PTR_ERR(p16), "P1_6 unavailable\n");
	p07 = devm_gpiod_get(dev, "p0-7", GPIOD_ASIS);
	if (IS_ERR(p07))
		return dev_err_probe(dev, PTR_ERR(p07), "P0_7 unavailable\n");
	p04 = devm_gpiod_get(dev, "p0-4", GPIOD_ASIS);
	if (IS_ERR(p04))
		return dev_err_probe(dev, PTR_ERR(p04), "P0_4 unavailable\n");

	ret = gpiod_direction_output(p15, 1);
	if (!ret)
		ret = gpiod_direction_output(p16, 1);
	if (!ret)
		ret = gpiod_direction_output(p07, 1);
	if (!ret)
		ret = gpiod_direction_output(p04, 0);
	if (ret)
		return dev_err_probe(dev, ret, "initial GPIO sequence failed\n");

	/* Only pulse once. Do not cycle the modem on a delayed USB attach. */
	msleep(2000);
	ret = gpiod_direction_output(p07, 0);
	if (ret)
		return dev_err_probe(dev, ret, "failed to release P0_7\n");
	dev_info(dev, "GPIO sequence complete, check USB enumeration\n");
	return 0;
}

static const struct of_device_id stx1090_fm650_of_match[] = {
	{ .compatible = "cuiot,stx1090-fm650" },
	{}
};

static struct platform_driver stx1090_fm650_driver = {
	.probe = stx1090_fm650_probe,
	.driver = {
		.name = "stx1090-fm650",
		.of_match_table = stx1090_fm650_of_match,
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(stx1090_fm650_driver);
