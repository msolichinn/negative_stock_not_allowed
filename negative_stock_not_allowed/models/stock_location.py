from odoo import api, fields, models


class StockLocation(models.Model):
    _inherit = 'stock.location'

    negative_stock_not_allowed = fields.Boolean(
        string="Negative Stock Not Allowed",
        compute='_compute_negative_stock_not_allowed', store=True, readonly=False, recursive=True,
        help="Refuse any stock operation that would leave a negative quantity on hand in this location.\n"
             "Changing this option also changes it on the sub-locations, where it can then be adjusted.",
    )

    @api.depends('location_id.negative_stock_not_allowed')
    def _compute_negative_stock_not_allowed(self):
        for location in self:
            if location.location_id:
                location.negative_stock_not_allowed = location.location_id.negative_stock_not_allowed
            else:
                # Keep the value of the locations at the top of the hierarchy.
                location.negative_stock_not_allowed = location.negative_stock_not_allowed

    def _is_negative_stock_blocked(self):
        """ Whether the quantity on hand must stay positive in this location.

        Virtual locations (customers, vendors, production, inventory loss) are
        negative by design, so the option has no effect on them.
        """
        self.ensure_one()
        return self.negative_stock_not_allowed and self.usage in ('internal', 'transit')
