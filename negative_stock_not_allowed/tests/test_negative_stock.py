from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import Form, TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval


@tagged('post_install', '-at_install')
class TestNegativeStock(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Negative Stock Company'})
        cls.env.user.company_ids += cls.company
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=cls.company.ids, lang='en_US'))
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.company.id)], limit=1)
        cls.stock = cls.warehouse.lot_stock_id
        cls.shelf = cls.env['stock.location'].create({'name': 'Shelf', 'location_id': cls.stock.id})
        cls.stock.negative_stock_not_allowed = True
        cls.customers = cls.env.ref('stock.stock_location_customers')
        cls.suppliers = cls.env.ref('stock.stock_location_suppliers')
        cls.product = cls._create_product('Table')
        cls.other_product = cls._create_product('Chair')

    @classmethod
    def _create_product(cls, name, **values):
        return cls.env['product.product'].create({
            'name': name, 'is_storable': True, **values,
        })

    def _set_stock(self, product, quantity, location=None, **kwargs):
        self.env['stock.quant']._update_available_quantity(product, location or self.stock, quantity, **kwargs)

    def _get_stock(self, product, location=None, **kwargs):
        return self.env['stock.quant']._get_available_quantity(
            product, location or self.stock, strict=True, allow_negative=True, **kwargs)

    def _create_move(self, product, quantity, source=None, dest=None, picking=None, **line_values):
        source, dest = source or self.stock, dest or self.customers
        return self.env['stock.move'].create({
            'product_id': product.id,
            'product_uom_qty': quantity,
            'location_id': source.id,
            'location_dest_id': dest.id,
            'picking_id': picking.id if picking else False,
            'picked': True,
            'move_line_ids': [Command.create({
                'product_id': product.id,
                'quantity': quantity,
                'location_id': source.id,
                'location_dest_id': dest.id,
                'picking_id': picking.id if picking else False,
                **line_values,
            })],
        })

    def _create_delivery(self, lines):
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.warehouse.out_type_id.id,
            'location_id': self.stock.id,
            'location_dest_id': self.customers.id,
        })
        for product, quantity in lines:
            self._create_move(product, quantity, picking=picking)
        picking.action_confirm()
        return picking

    def test_enough_stock(self):
        self._set_stock(self.product, 10)
        self._create_move(self.product, 10)._action_done()
        self.assertEqual(self._get_stock(self.product), 0)

    def test_delivery_blocked(self):
        self._set_stock(self.product, 10)
        picking = self._create_delivery([(self.product, 12)])
        with self.assertRaisesRegex(UserError, "Needed: 12, on hand: 10, missing: 2"):
            picking.button_validate()

    def test_all_shortages_in_one_message(self):
        self._set_stock(self.product, 1)
        available = self._create_product('Available')
        self._set_stock(available, 5)
        picking = self._create_delivery([(self.product, 3), (self.other_product, 4), (available, 5)])
        with self.assertRaises(UserError) as error:
            picking.button_validate()
        message = str(error.exception)
        self.assertIn("Table", message)
        self.assertIn("Chair", message)
        self.assertNotIn("Available", message)

    def test_same_product_on_several_lines(self):
        self._set_stock(self.product, 10)
        picking = self._create_delivery([(self.product, 6), (self.product, 6)])
        with self.assertRaisesRegex(UserError, "Needed: 12, on hand: 10, missing: 2"):
            picking.button_validate()

    def test_internal_transfer_blocked(self):
        with self.assertRaises(UserError):
            self._create_move(self.product, 1, dest=self.shelf)._action_done()

    def test_receipt_allowed(self):
        self._create_move(self.product, 5, source=self.suppliers, dest=self.stock)._action_done()
        self.assertEqual(self._get_stock(self.product), 5)

    def test_refilled_by_same_operation(self):
        """ Moves validated together are checked on their net result. """
        out_move = self._create_move(self.product, 5)
        in_move = self._create_move(self.product, 5, source=self.suppliers, dest=self.stock)
        (out_move + in_move)._action_done()
        self.assertEqual(self._get_stock(self.product), 0)

    def test_existing_negative_stock(self):
        """ Stock that is already negative can be fixed, but not made worse. """
        self._set_stock(self.product, -5)
        self._create_move(self.product, 2, source=self.suppliers, dest=self.stock)._action_done()
        self.assertEqual(self._get_stock(self.product), -3)
        with self.assertRaisesRegex(UserError, "Needed: 1, on hand: -3, missing: 4"):
            self._create_move(self.product, 1)._action_done()

    def test_inventory_adjustment(self):
        self._set_stock(self.product, -5)
        quant = self.env['stock.quant']._gather(self.product, self.stock)
        quant.with_context(inventory_mode=True).inventory_quantity = 0
        quant.action_apply_inventory()
        self.assertEqual(self._get_stock(self.product), 0)
        quant = self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.product.id, 'location_id': self.stock.id, 'inventory_quantity': -2,
        })
        with self.assertRaises(UserError):
            quant.action_apply_inventory()

    def test_scrap_blocked(self):
        scrap = self.env['stock.scrap'].create({
            'product_id': self.product.id, 'scrap_qty': 1, 'location_id': self.stock.id,
        })
        with self.assertRaises(UserError):
            scrap.do_scrap()

    def test_edit_done_line(self):
        self._set_stock(self.product, 10)
        move = self._create_move(self.product, 8)
        move._action_done()
        move.move_line_ids.quantity = 10
        self.assertEqual(self._get_stock(self.product), 0)
        with self.assertRaises(UserError), self.cr.savepoint():
            move.move_line_ids.quantity = 11
        move.move_line_ids.quantity = 4
        self.assertEqual(self._get_stock(self.product), 6)

    def test_edit_done_receipt(self):
        """ Lowering a receipt whose products already left is refused. """
        receipt = self._create_move(self.product, 10, source=self.suppliers, dest=self.stock)
        receipt._action_done()
        self._create_move(self.product, 8)._action_done()
        receipt.move_line_ids.quantity = 8
        with self.assertRaises(UserError):
            receipt.move_line_ids.quantity = 7

    def test_add_line_to_done_move(self):
        self._set_stock(self.product, 1)
        move = self._create_move(self.product, 1)
        move._action_done()
        with self.assertRaises(UserError):
            self.env['stock.move.line'].create({
                'move_id': move.id,
                'product_id': self.product.id,
                'quantity': 1,
                'location_id': self.stock.id,
                'location_dest_id': self.customers.id,
            })

    def test_lots(self):
        """ The stock of a lot does not cover the shortage of another one. """
        product = self._create_product('Cheese', tracking='lot')
        lot_1, lot_2 = self.env['stock.lot'].create([
            {'name': 'LOT-1', 'product_id': product.id}, {'name': 'LOT-2', 'product_id': product.id},
        ])
        self._set_stock(product, 10, lot_id=lot_1)
        self._create_move(product, 4, lot_id=lot_1.id)._action_done()
        with self.assertRaisesRegex(UserError, "LOT-2"):
            self._create_move(product, 1, lot_id=lot_2.id)._action_done()

    def test_lot_taken_from_untracked_stock(self):
        """ Odoo takes the quantity from the stock without lot when there is some. """
        product = self._create_product('Cheese', tracking='lot')
        lot = self.env['stock.lot'].create({'name': 'LOT-1', 'product_id': product.id})
        self._set_stock(product, 3)
        self._create_move(product, 3, lot_id=lot.id)._action_done()
        with self.assertRaises(UserError):
            self._create_move(product, 1, lot_id=lot.id)._action_done()

    def test_package_and_owner(self):
        package = self.env['stock.package'].create({'name': 'PACK-1'})
        owner = self.env['res.partner'].create({'name': 'Consignor'})
        self._set_stock(self.product, 5)
        with self.assertRaisesRegex(UserError, "PACK-1.*Consignor"):
            self._create_move(self.product, 1, package_id=package.id, owner_id=owner.id)._action_done()

    def test_unit_of_measure(self):
        self._set_stock(self.product, 23)
        dozen = self.env.ref('uom.product_uom_dozen')
        with self.assertRaisesRegex(UserError, "Needed: 24, on hand: 23, missing: 1"):
            self._create_move(self.product, 2, product_uom_id=dozen.id)._action_done()

    def test_rounding(self):
        """ Float noise is not a shortage. """
        self._set_stock(self.product, 0.3)
        for _i in range(3):
            self._create_move(self.product, 0.1)._action_done()
        self.assertAlmostEqual(self._get_stock(self.product), 0)

    def test_location_not_ticked(self):
        """ Nothing is refused unless the location is ticked. """
        self.stock.negative_stock_not_allowed = False
        self._create_move(self.product, 1)._action_done()
        self.assertEqual(self._get_stock(self.product), -1)

    def test_default(self):
        """ Installing the app or creating a warehouse does not block anything. """
        warehouse = self.env['stock.warehouse'].create({'name': 'Second', 'code': 'SEC'})
        self.assertFalse(warehouse.view_location_id.negative_stock_not_allowed)
        self.assertFalse(warehouse.lot_stock_id.negative_stock_not_allowed)

    def test_each_location_decides(self):
        """ Only the location the products leave from matters. """
        self.shelf.negative_stock_not_allowed = False
        self._create_move(self.product, 1, source=self.shelf, dest=self.stock)._action_done()
        self.assertEqual(self._get_stock(self.product, self.shelf), -1)
        self._create_move(self.product, 1, source=self.stock, dest=self.shelf)._action_done()
        with self.assertRaisesRegex(UserError, "Table"):
            self._create_move(self.product, 1, source=self.stock, dest=self.shelf)._action_done()

    def test_sub_locations(self):
        """ The option is passed on to the sub-locations, which can be adjusted. """
        bin_location = self.env['stock.location'].create({'name': 'Bin', 'location_id': self.shelf.id})
        self.assertTrue(self.shelf.negative_stock_not_allowed)
        self.assertTrue(bin_location.negative_stock_not_allowed)

        bin_location.negative_stock_not_allowed = False
        self.assertTrue(self.shelf.negative_stock_not_allowed)
        self._create_move(self.product, 1, source=bin_location)._action_done()
        with self.assertRaises(UserError), self.cr.savepoint():
            self._create_move(self.product, 1, source=self.shelf)._action_done()

        view_location = self.warehouse.view_location_id
        view_location.negative_stock_not_allowed = True
        locations = self.env['stock.location'].search([('id', 'child_of', view_location.id)])
        self.assertTrue(all(locations.mapped('negative_stock_not_allowed')))
        view_location.negative_stock_not_allowed = False
        self.assertFalse(any(locations.mapped('negative_stock_not_allowed')))

    def test_rename_keeps_option(self):
        self.shelf.negative_stock_not_allowed = False
        self.shelf.name = 'Renamed'
        self.stock.name = 'Renamed'
        self.assertTrue(self.stock.negative_stock_not_allowed)
        self.assertFalse(self.shelf.negative_stock_not_allowed)

    def test_consumable_and_virtual_locations(self):
        consumable = self._create_product('Screw', is_storable=False)
        self._create_move(consumable, 5)._action_done()
        self._create_move(self.product, 5, source=self.customers, dest=self.stock)._action_done()
        self.assertEqual(self._get_stock(self.product), 5)
        self.customers.negative_stock_not_allowed = True
        self._create_move(self.product, 5, source=self.customers, dest=self.stock)._action_done()
        self.assertEqual(self._get_stock(self.product), 10)

    def test_negative_stock_report(self):
        self._set_stock(self.product, -1)
        self._set_stock(self.other_product, 1)
        self.env['stock.quant'].flush_model()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'negative_stock_not_allowed.stock_quant_action_negative')
        domain = self.env['ir.actions.act_window'].browse(action['id']).domain
        quants = self.env['stock.quant'].search(
            [*safe_eval(domain), ('company_id', '=', self.company.id)])
        self.assertEqual(quants.product_id, self.product)

    def test_location_form(self):
        self.env.user.group_ids += (
            self.env.ref('stock.group_stock_manager') + self.env.ref('stock.group_stock_multi_locations'))
        with Form(self.stock) as form:
            form.negative_stock_not_allowed = False
        self.assertFalse(self.stock.negative_stock_not_allowed)
        self.stock.negative_stock_not_allowed = True
        with Form(self.env['stock.location']) as form:
            form.name = 'New Shelf'
            form.location_id = self.stock
            self.assertTrue(form.negative_stock_not_allowed)
        self.assertTrue(form.record.negative_stock_not_allowed)
