import json
import unittest

from app import app


class PSKolhapuriTestCase(unittest.TestCase):
    def setUp(self):
        app.config['TESTING'] = True
        app.config['WTF_CSRF_ENABLED'] = False
        self.client = app.test_client()

    def test_landing_page(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'PS Kolhapuri', response.data)
        self.assertIn(b'Signature Tan Kolhapuri', response.data)

    def test_login_page(self):
        response = self.client.get('/login')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Login', response.data)

    def test_cart_operations(self):
        response = self.client.post('/add-to-cart', data=json.dumps({'product_id': '0'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.data)['cart_count'], 1)

        response = self.client.get('/cart-details')
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data)
        self.assertEqual(data['count'], 1)
        self.assertEqual(data['items'][0]['name'], 'Signature Tan Kolhapuri')

        response = self.client.post('/checkout')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(json.loads(response.data)['success'])


if __name__ == '__main__':
    unittest.main()
