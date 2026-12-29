import { useEffect, useState } from 'react';
import axios from 'axios';
import { Check, Package, Pencil, Search, X } from 'lucide-react';
import toast from 'react-hot-toast';
import { useAuth } from '../../context/AuthContext';
import { formatRupees, itemPriceINR } from '../../currency';

const AdminProducts = () => {
  const { token } = useAuth();
  const [products, setProducts] = useState([]);
  const [search, setSearch] = useState('');
  const [editing, setEditing] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    axios.get('http://localhost:5000/api/products')
      .then(response => setProducts(response.data))
      .catch(() => toast.error('Unable to load products.'))
      .finally(() => setLoading(false));
  }, []);

  const startEdit = product => setEditing({
    id: product._id,
    category: product.category,
    price: itemPriceINR(product).toFixed(2),
    originalCategory: product.category,
    originalPrice: itemPriceINR(product),
  });

  const saveChanges = async () => {
    if (!editing.category.trim() || !/^\d+(\.\d{1,2})?$/.test(editing.price) || Number(editing.price) <= 0) {
      toast.error('Enter a valid category and positive INR price.');
      return;
    }
    const changes = {};
    if (editing.category.trim() !== editing.originalCategory) changes.category = editing.category.trim();
    if (Number(editing.price) !== editing.originalPrice) changes.price_inr = editing.price;
    if (Object.keys(changes).length === 0) {
      setEditing(null);
      return;
    }
    setSaving(true);
    try {
      const response = await axios.patch(`http://localhost:5000/api/admin/products/${editing.id}`, changes, { headers: { Authorization: `Bearer ${token}` } });
      setProducts(previous => previous.map(product => product._id === response.data._id ? response.data : product));
      setEditing(null);
      toast.success('Product updated successfully.');
    } catch (error) {
      toast.error(error.response?.data?.msg || 'Unable to save product changes.');
    } finally {
      setSaving(false);
    }
  };

  const query = search.trim().toLowerCase();
  const visibleProducts = products.filter(product => `${product.name} ${product.category}`.toLowerCase().includes(query));
  const categories = [...new Set(products.map(product => product.category))].sort();

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="flex items-center gap-3 text-2xl font-bold text-gray-900"><Package className="h-7 w-7 text-blue-600" /> Product Management</h1>
        <label className="relative block w-full max-w-xs">
          <Search className="absolute left-3 top-3 h-4 w-4 text-gray-400" />
          <input type="search" aria-label="Search products" placeholder="Search products or categories" value={search} onChange={event => setSearch(event.target.value)} className="w-full rounded-lg border border-gray-200 bg-white py-2 pl-9 pr-3 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" />
        </label>
      </div>
      <datalist id="product-categories">
        {categories.map(category => <option key={category} value={category} />)}
      </datalist>
      <div className="overflow-x-auto rounded-xl border border-gray-200 bg-white shadow-sm">
        <table className="min-w-full text-left text-sm">
          <thead className="bg-gray-50 text-xs font-bold uppercase tracking-wide text-gray-500">
            <tr><th className="px-5 py-4">Product</th><th className="px-5 py-4">Category</th><th className="px-5 py-4">Price (INR)</th><th className="px-5 py-4">Action</th></tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {loading && <tr><td colSpan={4} className="p-8 text-center text-gray-500">Loading products...</td></tr>}
            {!loading && visibleProducts.length === 0 && <tr><td colSpan={4} className="p-8 text-center text-gray-500">No products found.</td></tr>}
            {visibleProducts.map(product => {
              const isEditing = editing?.id === product._id;
              return (
                <tr key={product._id} className={isEditing ? 'bg-blue-50/50' : 'hover:bg-gray-50'}>
                  <td className="px-5 py-3"><div className="flex items-center gap-3"><img src={product.image_url} alt="" className="h-12 w-12 rounded-lg object-cover bg-gray-100" /><span className="font-semibold text-gray-900">{product.name}</span></div></td>
                  <td className="px-5 py-3">{isEditing ? <input aria-label={`Category for ${product.name}`} list="product-categories" maxLength={100} value={editing.category} disabled={saving} onChange={event => setEditing(previous => ({ ...previous, category: event.target.value }))} className="w-full min-w-32 rounded border border-gray-300 bg-white p-2" /> : <span className="text-gray-600">{product.category}</span>}</td>
                  <td className="px-5 py-3">{isEditing ? <div className="flex items-center gap-1 rounded border border-gray-300 bg-white px-2"><span className="text-gray-500">₹</span><input aria-label={`Price in INR for ${product.name}`} type="number" min="0.01" step="0.01" value={editing.price} disabled={saving} onChange={event => setEditing(previous => ({ ...previous, price: event.target.value }))} className="w-32 rounded p-2 focus:outline-none" /></div> : <span className="font-bold text-gray-900 whitespace-nowrap">{formatRupees(itemPriceINR(product))}</span>}</td>
                  <td className="px-5 py-3 whitespace-nowrap">
                    {isEditing ? (
                      <div className="flex items-center gap-2">
                        <button onClick={saveChanges} disabled={saving} className="flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-2 font-semibold text-white disabled:opacity-50"><Check className="h-4 w-4" />{saving ? 'Saving...' : 'Save'}</button>
                        <button onClick={() => setEditing(null)} disabled={saving} className="rounded-lg border border-gray-200 bg-white p-2 text-gray-600" aria-label="Cancel editing"><X className="h-4 w-4" /></button>
                      </div>
                    ) : <button onClick={() => startEdit(product)} disabled={Boolean(editing)} className="flex items-center gap-2 rounded-lg border border-gray-200 px-3 py-2 font-semibold text-blue-600 hover:bg-blue-50 disabled:opacity-40"><Pencil className="h-4 w-4" /> Edit</button>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
};

export default AdminProducts;
