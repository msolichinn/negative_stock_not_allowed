from collections import defaultdict
from contextlib import contextmanager

from odoo import _, api, models
from odoo.exceptions import UserError
from odoo.tools import SQL

PENDING_CHANGES = 'negative_stock_not_allowed.changes'


class StockQuant(models.Model):
    _inherit = 'stock.quant'

    @api.model
    def _update_available_quantity(self, product_id, location_id, quantity=False, reserved_quantity=False, lot_id=None, package_id=None, owner_id=None, in_date=None):
        result = super()._update_available_quantity(
            product_id, location_id, quantity=quantity, reserved_quantity=reserved_quantity,
            lot_id=lot_id, package_id=package_id, owner_id=owner_id, in_date=in_date)
        changes = self.env.cr.cache.get(PENDING_CHANGES)
        if quantity and changes is not None:
            key = (
                product_id.id,
                location_id.id,
                lot_id.id if lot_id else False,
                package_id.id if package_id else False,
                owner_id.id if owner_id else False,
            )
            changes[key] += quantity
        return result

    @api.model
    @contextmanager
    def _negative_stock_guard(self):
        """ Refuse the quantity changes made in the ``with`` block if they leave
        negative stock in a location that does not allow it.

        The check runs once, when the outermost block ends. Stock that goes below
        zero for an instant and is refilled by the same operation is accepted, and
        all the missing products are reported in a single message.
        """
        cache = self.env.cr.cache
        if PENDING_CHANGES in cache:
            yield
            return
        changes = cache[PENDING_CHANGES] = defaultdict(float)
        try:
            yield
        finally:
            cache.pop(PENDING_CHANGES, None)
        self.sudo()._check_negative_stock(changes)

    @api.model
    def _check_negative_stock(self, changes):
        """ Raise if stock that was decreased is now negative.

        :param dict changes: net quantity change, in the unit of the product, by
            (product_id, location_id, lot_id, package_id, owner_id)
        """
        decreased = {key: -change for key, change in changes.items() if change < 0}
        if not decreased:
            return

        locations = self.env['stock.location'].browse({key[1] for key in decreased})
        locations = locations.filtered(lambda location: location._is_negative_stock_blocked())
        decreased = {key: quantity for key, quantity in decreased.items() if key[1] in locations._ids}
        if not decreased:
            return

        self._lock_negative_stock({key[:2] for key in decreased})
        on_hand = {
            (product.id, location.id, lot.id, package.id, owner.id): quantity
            for product, location, lot, package, owner, quantity in self._read_group(
                [
                    ('product_id', 'in', [key[0] for key in decreased]),
                    ('location_id', 'in', [key[1] for key in decreased]),
                ],
                ['product_id', 'location_id', 'lot_id', 'package_id', 'owner_id'],
                ['quantity:sum'],
            )
        }
        shortages = []
        for key, quantity in decreased.items():
            product = self.env['product.product'].browse(key[0])
            remaining = on_hand.get(key, 0.0)
            if product.uom_id.compare(remaining, 0) < 0:
                shortages.append((key, quantity, remaining))
        if shortages:
            raise UserError(self._get_negative_stock_message(shortages))

    @api.model
    def _lock_negative_stock(self, products_locations):
        """ Wait for the other transactions changing the same stock.

        When a quant is locked by another user, Odoo does not wait: it creates a
        second quant, possibly negative, and merges both later. Two users could
        then each ship the last unit. Locking the quants makes the second
        transaction fail with a serialization error, which Odoo retries
        automatically with up-to-date quantities.
        """
        self.flush_model()
        self.env.cr.execute(SQL(
            "SELECT id FROM stock_quant WHERE (product_id, location_id) IN %s ORDER BY id FOR NO KEY UPDATE",
            tuple(products_locations),
        ))

    @api.model
    def _get_negative_stock_message(self, shortages):
        """ Build the error message.

        :param list shortages: tuples (key, quantity taken, quantity left), where
            key is (product_id, location_id, lot_id, package_id, owner_id)
        """
        lines = []
        for (product_id, location_id, lot_id, package_id, owner_id), taken, remaining in shortages:
            product = self.env['product.product'].browse(product_id)
            uom = product.uom_id
            place = [self.env['stock.location'].browse(location_id).display_name]
            if lot_id:
                place.append(_("Lot/Serial: %s", self.env['stock.lot'].browse(lot_id).name))
            if package_id:
                place.append(_("Package: %s", self.env['stock.package'].browse(package_id).display_name))
            if owner_id:
                place.append(_("Owner: %s", self.env['res.partner'].browse(owner_id).display_name))
            lines.append(_(
                "- %(product)s (%(place)s)\n"
                "  Needed: %(needed)s, on hand: %(on_hand)s, missing: %(missing)s %(uom)s",
                product=product.display_name,
                place=", ".join(place),
                needed=self._format_negative_stock_quantity(uom, taken),
                on_hand=self._format_negative_stock_quantity(uom, remaining + taken),
                missing=self._format_negative_stock_quantity(uom, -remaining),
                uom=uom.name,
            ))
        return _(
            "Negative stock is not allowed. There is not enough quantity on hand for:\n\n%(lines)s\n\n"
            "Receive or count the missing stock, or reduce the quantity.",
            lines="\n".join(lines),
        )

    @api.model
    def _format_negative_stock_quantity(self, uom, quantity):
        return f"{uom.round(quantity) + 0.0:.10f}".rstrip('0').rstrip('.')
