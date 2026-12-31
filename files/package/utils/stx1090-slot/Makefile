include $(TOPDIR)/rules.mk

PKG_NAME:=stx1090-slot
PKG_VERSION:=1.0
PKG_RELEASE:=1

PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_NAME)-$(PKG_VERSION)
PKG_LICENSE:=GPL-2.0-or-later

include $(INCLUDE_DIR)/package.mk

define Package/stx1090-slot
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=CUIoT 5GCPE-6 (STX1090) dual-slot boot manager and LuCI view
  DEPENDS:=@TARGET_ramips_mt7621 +mtd
endef

define Package/stx1090-slot/description
 Safely inspects and updates the U-Boot A/B dual-slot zone partition (mtd5)
 on CUIoT 5GCPE-6 (STX1090) with Adler-32 validation, Slot B integrity check,
 flash readback verification, and a LuCI management view.
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
	$(CP) ./src/* $(PKG_BUILD_DIR)/
endef

define Build/Configure
endef

define Build/Compile
	$(TARGET_CC) $(TARGET_CFLAGS) -Wall -Wextra $(TARGET_LDFLAGS) \
		-o $(PKG_BUILD_DIR)/stx1090-slot $(PKG_BUILD_DIR)/stx1090-slot.c
endef

define Package/stx1090-slot/install
	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/stx1090-slot $(1)/usr/sbin/stx1090-slot
	$(INSTALL_DIR) $(1)/usr/share/luci/menu.d
	$(INSTALL_DATA) ./files/luci-app-stx1090-slot.menu.json \
		$(1)/usr/share/luci/menu.d/luci-app-stx1090-slot.json
	$(INSTALL_DIR) $(1)/usr/share/rpcd/acl.d
	$(INSTALL_DATA) ./files/luci-app-stx1090-slot.acl.json \
		$(1)/usr/share/rpcd/acl.d/luci-app-stx1090-slot.json
	$(INSTALL_DIR) $(1)/www/luci-static/resources/view/system
	$(INSTALL_DATA) ./files/stx1090-slot.js \
		$(1)/www/luci-static/resources/view/system/stx1090-slot.js
endef

$(eval $(call BuildPackage,stx1090-slot))
