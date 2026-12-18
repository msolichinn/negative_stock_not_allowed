from odoo import api, models


class StockMoveLine(models.Model):
    _inherit = 'stock.move.line'

    # Validated transfers can still be edited once unlocked: changing or adding a
    # done line moves stock without going through stock.move._action_done().

    @api.model_create_multi
    def create(self, vals_list):
        with self.env['stock.quant']._negative_stock_guard():
            return super().create(vals_list)

    def write(self, vals):
        with self.env['stock.quant']._negative_stock_guard():
            return super().write(vals)
