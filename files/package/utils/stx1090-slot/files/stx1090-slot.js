'use strict';
'require view';
'require fs';
'require rpc';
'require ui';
'require uci';

var callReboot = rpc.declare({
	object: 'system',
	method: 'reboot',
	expect: { result: 0 }
});

function execSlotCmd(subcmd) {
	return fs.exec('/usr/sbin/stx1090-slot', [subcmd]).then(function(res) {
		var payload = null;
		try {
			payload = JSON.parse((res && res.stdout) ? res.stdout.trim() : '');
		} catch (e) {
			throw new Error('解析槽位工具返回数据失败：' + ((res && (res.stderr || res.stdout)) || e.message));
		}
		if (!payload || !payload.ok) {
			throw new Error((payload && payload.error) ? payload.error : '槽位操作执行失败');
		}
		return payload;
	});
}

return view.extend({
	load: function() {
		return Promise.all([
			execSlotCmd('status').catch(function(err) {
				return { ok: false, error: err.message || String(err) };
			}),
			uci.changes().catch(function() { return {}; })
		]);
	},

	renderBadge: function(st) {
		var bg = '#475569';
		if (st.mode === 'permanent_a')
			bg = '#059669';
		else if (st.mode === 'trial_a' || st.mode === 'guard_a')
			bg = '#d97706';
		else if (st.mode === 'pending_b')
			bg = '#dc2626';

		return E('span', {
			'style': 'display:inline-block;padding:3px 10px;border-radius:999px;color:#fff;font-weight:600;font-size:12px;background:' + bg
		}, st.mode_text || st.mode);
	},

	runAction: function(subcmd, doReboot) {
		var self = this;
		ui.showModal('正在写入并校验启动标记…', [
			E('p', { 'class': 'spinning' }, '正在更新 zone (mtd5) 并执行 1 MiB 闪存回读校验，请勿断电…')
		]);

		return execSlotCmd(subcmd).then(function(res) {
			if (!doReboot) {
				ui.hideModal();
				ui.addNotification(null, E('p', res.message || '启动标记更新成功。'), 'info');
				return self.refreshView(res);
			}

			return callReboot().then(function(rc) {
				if (rc !== 0) {
					ui.hideModal();
					ui.addNotification(null, E('p', '启动标记已切至原厂 B 槽，但自动重启命令返回异常代码：' + rc), 'warning');
					return self.refreshView(res);
				}
				ui.showModal('正在重启进入原厂 B 槽…', [
					E('p', { 'class': 'spinning' }, '路由器正在重启进入联通雁飞原厂系统（192.168.1.1），预计耗时约 60~90 秒…'),
					E('p', { 'style': 'margin-top:8px;color:#64748b;font-size:13px;' },
						'提示：在原厂系统下如需切回 ImmortalWrt，打开电脑端【刷机向导 V5.2】点击【从原厂 B 免重刷切回 A 槽】即可秒切回，无需重新刷写固件。')
				]);
				window.setTimeout(function() {
					window.location.href = 'http://' + window.location.hostname + '/';
				}, 75000);
			});
		}).catch(function(err) {
			ui.hideModal();
			ui.addNotification(null, E('p', '操作失败：' + (err.message || String(err))), 'danger');
		});
	},

	confirmCommitA: function() {
		var self = this;
		ui.showModal('确认固化当前 A 槽（永久启动）', [
			E('p', '固化后，路由器日常重启、断电恢复都将固定进入当前 A 槽 ImmortalWrt 系统，不再自动回滚原厂 B 槽。'),
			E('p', { 'style': 'color:#64748b;font-size:13px;' }, '建议在确认有线、双频 Wi-Fi 与 5G 蜂窝上网均正常后再执行固化。'),
			E('div', { 'class': 'right' }, [
				E('button', { 'class': 'btn', 'click': ui.hideModal }, '取消'),
				' ',
				E('button', {
					'class': 'btn cbi-button-positive important',
					'click': function() { self.runAction('commit-a', false); }
				}, '确认固化 A 槽')
			])
		]);
	},

	confirmGuardA: function() {
		var self = this;
		ui.showModal('开启升级防砖保护（单次试启动）', [
			E('p', '此操作会将 zone 启动记录设为单次试启动（Img=0, runstatus=1）：'),
			E('ul', { 'style': 'margin:8px 0 12px 20px;line-height:1.7;' }, [
				E('li', '非常适合在【系统 → 备份与升级】刷入新编译的 sysupgrade.bin 之前点击；'),
				E('li', '升级重启后新固件会试跑一次：若新固件启动异常，只需断电重启一次即可自动回退到原厂 B 槽；'),
				E('li', '确认新固件运行稳定后，回到本页再点一次【固化当前 A 槽】即可恢复永久启动。')
			]),
			E('div', { 'class': 'right' }, [
				E('button', { 'class': 'btn', 'click': ui.hideModal }, '取消'),
				' ',
				E('button', {
					'class': 'btn cbi-button-action important',
					'click': function() { self.runAction('guard-a', false); }
				}, '确认开启单次试启动保护')
			])
		]);
	},

	confirmSwitchB: function() {
		var self = this;
		ui.showModal('确认切换回原厂 B 槽系统', [
			E('p', '即将把下次启动目标切换为只读保护的【原厂 B 槽（Smawave 原厂后台）】：'),
			E('ul', { 'style': 'margin:8px 0 12px 20px;line-height:1.7;' }, [
				E('li', '当前 A 槽中的 ImmortalWrt 系统与全部配置均完整保留，不会被清除；'),
				E('li', '进入原厂系统后，随时可用电脑端【刷机向导 V5.2】点击【从原厂 B 免重刷切回 A 槽】秒切回 ImmortalWrt。')
			]),
			E('div', { 'class': 'right' }, [
				E('button', { 'class': 'btn', 'click': ui.hideModal }, '取消'),
				' ',
				E('button', {
					'class': 'btn cbi-button-action',
					'click': function() { self.runAction('switch-b', false); }
				}, '仅切槽（稍后手动重启）'),
				' ',
				E('button', {
					'class': 'btn cbi-button-negative important',
					'click': function() { self.runAction('switch-b', true); }
				}, '切回原厂 B 槽并立即重启')
			])
		]);
	},

	refreshView: function(newState) {
		var container = document.getElementById('stx1090-slot-root');
		if (!container)
			return;
		var next = this.buildContent(newState, {});
		container.parentNode.replaceChild(next, container);
	},

	buildContent: function(st, changes) {
		var self = this;

		if (!st || !st.ok) {
			return E('div', { 'id': 'stx1090-slot-root', 'class': 'cbi-map' }, [
				E('h2', '双系统切换（A/B 双槽管理）'),
				E('div', { 'class': 'alert-message danger' }, [
					E('strong', '无法读取双槽启动状态：'),
					E('span', (st && st.error) ? st.error : '未知错误')
				])
			]);
		}

		var hasUnsaved = false;
		for (var k in (changes || {})) {
			if (Object.prototype.hasOwnProperty.call(changes, k)) {
				hasUnsaved = true;
				break;
			}
		}

		var banner = null;
		if (st.mode === 'trial_a') {
			banner = E('div', { 'class': 'alert-message warning' }, [
				E('strong', '当前处于 A 槽试启动状态：'),
				'下次重启或断电后 U-Boot 会自动回退至原厂 B 槽。确认网络与 Wi-Fi 正常后，请点击下方【固化当前 A 槽】即可永久保留在 ImmortalWrt。'
			]);
		} else if (st.mode === 'pending_b') {
			banner = E('div', { 'class': 'alert-message warning' }, [
				E('strong', '已预约切回原厂 B 槽：'),
				'下次重启将进入原厂系统。如需取消并继续留在 ImmortalWrt，请点击【固化当前 A 槽】。'
			]);
		}

		var rows = [
			['当前运行槽位', 'A 槽 · ImmortalWrt 24.10（kernel=mtd7, ubi=mtd9）'],
			['启动记录状态', this.renderBadge(st)],
			['zone 分区参数', 'mtd5 · Img=' + st.img + ' · runstatus=' + st.runstatus + ' · Adler32=' + st.crc + '（校验通过）'],
			['A 槽健康自检', E('span', { 'style': 'color:' + (st.health_ok ? '#059669' : '#dc2626') + ';font-weight:600;' },
				(st.health_ok ? '通过：' : '异常：') + (st.health_detail || ''))],
			['原厂 B 槽保底自检', E('span', { 'style': 'color:' + (st.slot_b_ready ? '#059669' : '#dc2626') + ';font-weight:600;' },
				(st.slot_b_ready ? '完好：' : '异常：') + (st.slot_b_detail || ''))]
		];

		var tbl = E('table', { 'class': 'table cbi-section-table' },
			rows.map(function(r) {
				return E('tr', { 'class': 'tr' }, [
					E('td', { 'class': 'td left', 'width': '28%', 'style': 'font-weight:600;' }, r[0]),
					E('td', { 'class': 'td left' }, [r[1]])
				]);
			})
		);

		var btnCommit = E('button', {
			'class': 'cbi-button cbi-button-positive important',
			'disabled': (!st.health_ok || st.mode === 'permanent_a') ? 'disabled' : null,
			'click': function() { self.confirmCommitA(); }
		}, st.mode === 'permanent_a' ? '当前 A 槽已永久固化' : '固化当前 A 槽（永久启动）');

		var btnGuard = E('button', {
			'class': 'cbi-button cbi-button-action',
			'disabled': (!st.slot_b_ready || st.mode === 'guard_a') ? 'disabled' : null,
			'click': function() { self.confirmGuardA(); }
		}, st.mode === 'guard_a' ? '已开启单次升级防砖保护' : '开启升级防砖保护（单次试启动）');

		var btnSwitchB = E('button', {
			'class': 'cbi-button cbi-button-negative',
			'disabled': !st.slot_b_ready ? 'disabled' : null,
			'click': function() { self.confirmSwitchB(); }
		}, '一键切换回原厂 B 槽');

		return E('div', { 'id': 'stx1090-slot-root', 'class': 'cbi-map' }, [
			E('h2', '双系统切换（联通雁飞 STX1090 A/B 双槽管理）'),
			E('div', { 'class': 'cbi-map-descr' },
				'管理原厂 U-Boot 1.1.4 双系统启动分区（zone / mtd5）。原厂 B 槽（kernel1 + ubi1）全程只读保护，每次修改均自动执行 Adler-32 校验与 1 MiB 闪存回读核验。'),
			hasUnsaved ? E('div', { 'class': 'alert-message warning' }, '提示：系统存在尚未保存应用的 UCI 配置更改，切换并重启前请先确认是否需要保存。') : E('span'),
			banner || E('span'),
			E('div', { 'class': 'cbi-section' }, [
				E('h3', '当前双槽状态'),
				tbl
			]),
			E('div', { 'class': 'cbi-section' }, [
				E('h3', '槽位切换与防砖操作'),
				E('div', { 'class': 'cbi-section-descr' },
					'日常稳定使用请保持【A 槽已固化】；后续在网页刷入新版 sysupgrade.bin 升级包前，可先点【开启升级防砖保护】获得单次自动回滚原厂保护；需要用原厂后台功能（如双卡切卡）时可一键切回原厂 B 槽。'),
				E('div', { 'style': 'display:flex;flex-wrap:wrap;gap:12px;padding:10px 4px 14px 4px;' }, [
					btnCommit,
					btnGuard,
					btnSwitchB
				])
			])
		]);
	},

	render: function(data) {
		return this.buildContent(data[0], data[1]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
