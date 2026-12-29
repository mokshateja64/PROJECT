import { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { Check, Package, Pencil, Plus, Search } from 'lucide-react';
import toast from 'react-hot-toast';
import { useAuth } from '../../context/AuthContext';
import { formatRupees, itemPriceINR } from '../../currency';

const CATALOG_API = 'http://localhost:5000/api/products';
const ADMIN_PRODUCTS_API = 'http://localhost:5000/api/admin/products';
const INPUT_CLASS = 'mt-1 w-full rounded-lg border border-gray-300 bg-white p-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500';
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;

const AdminProducts = () => {
  const { token } = useAuth();
  const [products, setProducts] = useState([]);
  const [search, setSearch] = useState('');
  const [form, setForm] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [uploadPreview, setUploadPreview] = useState('');
  const formHeading = useRef(null);
  const fileInput = useRef(null);

  useEffect(() => {
    axios.get(CATALOG_API)
      .then(response => setProducts(response.data))
      .catch(() => toast.error('Unable to load products.'))
      .finally(() => setLoading(false));
  }, []);

  const imageFile = form?.imageFile;
  useEffect(() => {
    if (!imageFile) {
      setUploadPreview('');
      return;
    }
    const url = URL.createObjectURL(imageFile);
    setUploadPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [imageFile]);

  const formOpen = form !== null;
  useEffect(() => {
    if (formOpen) formHeading.current?.focus();
  }, [formOpen]);

  const openForm = product => setForm({
    original: product,
    name: product?.name ?? '',
    category: product?.category ?? '',
    price: product ? itemPriceINR(product).toFixed(2) : '',
    description: product?.description ?? '',
    imageUrl: '',
    imageFile: null,
  });

  const updateField = (key, value) => setForm(previous => ({ ...previous, [key]: value }));

  const saveProduct = async event => {
    event.preventDefault();
    const { original, imageFile, imageUrl } = form;
    const details = {
      name: form.name.trim(),
      category: form.category.trim(),
      price_inr: form.price,
      description: form.description.trim(),
    };
    if (!details.name || !details.category || !/^\d+(\.\d{1,2})?$/.test(details.price_inr) || Number(details.price_inr) <= 0) {
      toast.error('Enter a product name, category, and positive INR price.');
      return;
    }
    if (!original && !imageFile && !imageUrl.trim()) {
      toast.error('Add a product image or image URL.');
      return;
    }
    if (imageFile?.size > MAX_IMAGE_BYTES) {
      toast.error('Choose an image of 5 MB or less.');
      return;
    }
    const changes = { ...details };
    if (original) {
      if (details.name === original.name) delete changes.name;
      if (details.category === original.category) delete changes.category;
      if (Number(details.price_inr) === itemPriceINR(original)) delete changes.price_inr;
      if (details.description === (original.description ?? '')) delete changes.description;
    }
    if (imageUrl.trim()) changes.image_url = imageUrl.trim();
    if (!imageFile && Object.keys(changes).length === 0) {
      setForm(null);
      return;
    }

    let payload = changes;
    if (imageFile) {
      payload = new FormData();
      Object.entries(changes).forEach(([field, value]) => payload.append(field, value));
      payload.append('image', imageFile);
    }
    const config = { headers: { Authorization: `Bearer ${token}` } };
    setSaving(true);
    try {
      const response = original
        ? await axios.patch(`${ADMIN_PRODUCTS_API}/${original._id}`, payload, config)
        : await axios.post(ADMIN_PRODUCTS_API, payload, config);
      setProducts(previous => original
        ? previous.map(product => product._id === response.data._id ? response.data : product)
        : [response.data, ...previous]);
      if (!original) setSearch('');
      setForm(null);
      toast.success(original ? 'Product updated.' : 'Product added to the shop.');
    } catch (error) {
      toast.error(error.response?.data?.msg || 'Unable to save the product.');
    } finally {
      setSaving(false);
    }
  };

  const query = search.trim().toLowerCase();
  const visibleProducts = products.filter(product => `${product.name} ${product.category}`.toLowerCase().includes(query));
  const categories = [...new Set(products.map(product => product.category).filter(Boolean))].sort();
  const preview = uploadPreview || (form?.imageUrl.match(/^https?:\/\//i) ? form.imageUrl : form?.original?.image_url);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="flex items-center gap-3 text-2xl font-bold text-gray-900"><Package className="h-7 w-7 text-blue-600" /> Product Management</h1>
        <div className="flex flex-wrap items-center gap-3">
          <label className="relative block">
            <Search className="absolute left-3 top-3 h-4 w-4 text-gray-400" />
            <input type="search" aria-label="Search products" placeholder="Search products or categories" value={search} onChange={event => setSearch(event.target.value)} className="w-full rounded-lg border border-gray-200 bg-white py-2 pl-9 pr-3 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" />
          </label>
          <button type="button" onClick={() => openForm(null)} disabled={formOpen || loading} className="flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50">
            <Plus className="h-4 w-4" /> Add product
          </button>
        </div>
      </div>
      <datalist id="product-categories">
        {categories.map(category => <option key={category} value={category} />)}
      </datalist>
      {form && (
        <section className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm sm:p-6">
          <h2 ref={formHeading} tabIndex={-1} className="text-lg font-bold text-gray-900 focus:outline-none">
            {form.original ? 'Edit product' : 'Add product'}
          </h2>
          <form onSubmit={saveProduct} className="mt-4">
            <fieldset disabled={saving} className="grid gap-4 md:grid-cols-2">
              <label className="block text-sm font-medium text-gray-800">
                Product name
                <input required maxLength={150} value={form.name} onChange={event => updateField('name', event.target.value)} className={INPUT_CLASS} />
              </label>
              <label className="block text-sm font-medium text-gray-800">
                Category
                <input required maxLength={100} list="product-categories" value={form.category} onChange={event => updateField('category', event.target.value)} className={INPUT_CLASS} />
              </label>
              <label className="block text-sm font-medium text-gray-800">
                Price (₹)
                <input required type="number" min="0.01" step="0.01" value={form.price} onChange={event => updateField('price', event.target.value)} className={INPUT_CLASS} />
              </label>
              <label className="block text-sm font-medium text-gray-800">
                Image URL
                <input type="url" maxLength={2048} disabled={Boolean(imageFile)} placeholder="https://…" value={form.imageUrl} onChange={event => updateField('imageUrl', event.target.value)} className={INPUT_CLASS} />
              </label>
              <div className="md:col-span-2">
                <label htmlFor="product-image" className="block text-sm font-medium text-gray-800">Upload image</label>
                <input id="product-image" ref={fileInput} type="file" accept="image/jpeg,image/png,image/webp" onChange={event => {
                  const file = event.target.files[0];
                  if (file?.size > MAX_IMAGE_BYTES) {
                    event.target.value = '';
                    updateField('imageFile', null);
                    toast.error('Choose an image of 5 MB or less.');
                    return;
                  }
                  if (file) setForm(previous => ({ ...previous, imageFile: file, imageUrl: '' }));
                  else updateField('imageFile', null);
                }} className={INPUT_CLASS} />
                <p className="mt-1 text-xs text-gray-600">JPG, PNG, or WebP up to 5 MB. You can also paste an image URL.</p>
                {imageFile && (
                  <button type="button" onClick={() => {
                    fileInput.current.value = '';
                    updateField('imageFile', null);
                  }} className="mt-2 text-sm font-semibold text-blue-700 hover:underline">Clear selected file</button>
                )}
                {preview && <img src={preview} alt="Product image preview" className="mt-3 h-24 w-24 rounded-lg bg-gray-100 object-contain" />}
              </div>
              <label className="block text-sm font-medium text-gray-800 md:col-span-2">
                Description (optional)
                <textarea rows={3} maxLength={2000} value={form.description} onChange={event => updateField('description', event.target.value)} className={INPUT_CLASS} />
              </label>
            </fieldset>
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <button disabled={saving} className="flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50">
                <Check className="h-4 w-4" />{saving ? 'Saving…' : form.original ? 'Save changes' : 'Add product'}
              </button>
              <button type="button" onClick={() => setForm(null)} disabled={saving} className="rounded-lg border border-gray-200 px-4 py-2 text-sm font-semibold text-gray-700 disabled:opacity-50">Cancel</button>
            </div>
          </form>
        </section>
      )}
      <div className="overflow-x-auto rounded-xl border border-gray-200 bg-white shadow-sm">
        <table className="min-w-full text-left text-sm">
          <thead className="bg-gray-50 text-xs font-bold uppercase tracking-wide text-gray-500">
            <tr><th className="px-5 py-4">Product</th><th className="px-5 py-4">Category</th><th className="px-5 py-4">Price (INR)</th><th className="px-5 py-4">Action</th></tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {loading && <tr><td colSpan={4} className="p-8 text-center text-gray-500">Loading products…</td></tr>}
            {!loading && visibleProducts.length === 0 && <tr><td colSpan={4} className="p-8 text-center text-gray-500">No products found.</td></tr>}
            {visibleProducts.map(product => (
              <tr key={product._id} className={form?.original?._id === product._id ? 'bg-blue-50/50' : 'hover:bg-gray-50'}>
                <td className="px-5 py-3"><div className="flex items-center gap-3"><img src={product.image_url} alt="" className="h-12 w-12 rounded-lg object-cover bg-gray-100" /><span className="font-semibold text-gray-900">{product.name}</span></div></td>
                <td className="px-5 py-3 text-gray-600">{product.category}</td>
                <td className="px-5 py-3 font-bold text-gray-900 whitespace-nowrap">{formatRupees(itemPriceINR(product))}</td>
                <td className="px-5 py-3">
                  <button type="button" onClick={() => openForm(product)} disabled={formOpen} aria-label={`Edit ${product.name}`} className="flex items-center gap-2 rounded-lg border border-gray-200 px-3 py-2 font-semibold text-blue-600 hover:bg-blue-50 disabled:opacity-40"><Pencil className="h-4 w-4" /> Edit</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};

export default AdminProducts;
