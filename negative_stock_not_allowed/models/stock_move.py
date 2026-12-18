from odoo import models


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_done(self, cancel_backorder=False):
        with self.env['stock.quant']._negative_stock_guard():
            return super()._action_done(cancel_backorder=cancel_backorder)
