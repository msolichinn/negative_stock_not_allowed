====================
Block Negative Stock
====================

Choose the locations where the quantity on hand can never go below zero.

Installation
============

#. Copy the ``negative_stock_not_allowed`` folder into your addons folder.
#. Restart Odoo, then open *Apps* and click *Update Apps List*.
#. Search for *Block Negative Stock* and click *Activate*.

Nothing is blocked until you tick a location.

Configuration
=============

#. Go to *Inventory > Configuration > Settings* and enable *Storage Locations*.
   Odoo only shows the *Locations* menu when this option is enabled.
#. Go to *Inventory > Configuration > Locations* and open a location.
#. Tick *Negative Stock Not Allowed*.

The sub-locations follow: ticking *WH/Stock* also ticks *WH/Stock/Shelf A*. You
can then untick *WH/Stock/Shelf A* on its own. Changing *WH/Stock* again updates
all its sub-locations again. A new sub-location starts with the value of its
parent.

To cover a whole warehouse, tick its top location, such as *WH*. Remove the
*Internal* filter from the list to see it.

To change several locations at once, select them in the list and edit the
*Negative Stock Not Allowed* column.

Clean up existing negative stock
================================

Go to *Inventory > Reporting > Negative Stock*. In a ticked location, products
that are already negative can be received and counted, but they cannot become
more negative.

What is checked
===============

* The check applies to the location the products leave from.
* The quantity on hand is checked per product, lot or serial number, package and
  owner.
* Moves validated together are checked on their net result.

Known limitations
=================

* Point of Sale: Odoo completes the sale even when its delivery is refused. The
  stock does not become negative, and the delivery stays open until there is
  enough stock.
* The app does not warn on quotations or sales orders.

Changelog
=========

19.0.1.0.0
    First release.
